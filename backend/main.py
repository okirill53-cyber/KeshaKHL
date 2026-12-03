import os, json, sqlite3, math, secrets
from datetime import datetime, date, timezone
from zoneinfo import ZoneInfo
from typing import Optional
import httpx
from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

DB=os.getenv("DATABASE_PATH","/data/keshakhl.db")
ADMIN_TOKEN=os.getenv("ADMIN_TOKEN","")
TZ=ZoneInfo("Asia/Yekaterinburg")
app=FastAPI(title="KeshaKHL API",version="1.0.0")
app.add_middleware(CORSMiddleware,allow_origins=os.getenv("CORS_ORIGINS","*").split(","),allow_methods=["*"],allow_headers=["*"])

def conn():
    os.makedirs(os.path.dirname(DB) or ".",exist_ok=True)
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row
    c.executescript("""
    CREATE TABLE IF NOT EXISTS matches(id TEXT PRIMARY KEY, game_date TEXT, home TEXT, away TEXT, status TEXT, raw TEXT, updated_at TEXT);
    CREATE TABLE IF NOT EXISTS odds(id INTEGER PRIMARY KEY AUTOINCREMENT, match_id TEXT, bookmaker TEXT, market TEXT, selection TEXT, line REAL, price REAL, captured_at TEXT);
    CREATE TABLE IF NOT EXISTS evidence(id INTEGER PRIMARY KEY AUTOINCREMENT, match_id TEXT, kind TEXT, subject TEXT, value TEXT, source TEXT, captured_at TEXT);
    CREATE TABLE IF NOT EXISTS predictions(id INTEGER PRIMARY KEY AUTOINCREMENT, prediction_date TEXT UNIQUE, match_id TEXT, home TEXT, away TEXT, market TEXT, selection TEXT, odds REAL, probability REAL, ev REAL, rationale TEXT, risks TEXT, status TEXT DEFAULT 'pending', model_version TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS results(match_id TEXT PRIMARY KEY, home_score INTEGER, away_score INTEGER, final_status TEXT, recorded_at TEXT);
    CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT, payload TEXT, created_at TEXT);
    """); c.commit(); return c

def admin(x_admin_token: Optional[str]=Header(default=None)):
    if not ADMIN_TOKEN: raise HTTPException(503,"Set ADMIN_TOKEN on the server before enabling write operations")
    if not x_admin_token or not secrets.compare_digest(x_admin_token,ADMIN_TOKEN): raise HTTPException(401,"Invalid admin token")

class MatchIn(BaseModel):
    id:str; game_date:str; home:str; away:str; status:str="scheduled"; raw:dict={}
class OddsIn(BaseModel):
    match_id:str; bookmaker:str; market:str; selection:str; line:Optional[float]=None
    price:float=Field(gt=1.0,le=1000)
class EvidenceIn(BaseModel):
    match_id:str; kind:str; subject:str; value:str; source:str
class PredictionIn(BaseModel):
    match_id:str; market:str; selection:str; odds:float=Field(gt=1.58,le=5.0)
    probability:float=Field(gt=0,lt=1); rationale:str=Field(min_length=20)
    risks:str=""; model_version:str="manual-reviewed-v1"

@app.get("/health")
def health():
    c=conn(); c.close()
    return {"ok":True,"service":"KeshaKHL API","db":"ok","timezone":"Asia/Yekaterinburg"}

@app.get("/api/today")
def today():
    d=datetime.now(TZ).date().isoformat()
    c=conn()
    rows=c.execute("SELECT * FROM matches WHERE substr(game_date,1,10)=? ORDER BY game_date",(d,)).fetchall()
    c.close()
    return {"date":d,"matches":[{"id":r["id"],"date":r["game_date"],"home":r["home"],"away":r["away"],"name":r["home"]+" — "+r["away"],"status":r["status"]} for r in rows]}

@app.get("/api/matches")
def matches(from_date:Optional[str]=None,to_date:Optional[str]=None):
    c=conn(); q="SELECT * FROM matches"; p=[]
    if from_date: q+=" WHERE game_date>=?"; p.append(from_date)
    if to_date: q+=(" AND " if p else " WHERE " )+"game_date<=?"; p.append(to_date)
    q+=" ORDER BY game_date"
    rows=c.execute(q,p).fetchall(); c.close()
    return {"matches":[dict(r) for r in rows]}

@app.get("/api/prediction/latest")
def latest():
    c=conn(); r=c.execute("SELECT * FROM predictions ORDER BY prediction_date DESC LIMIT 1").fetchone(); c.close()
    if not r:return {"empty":True,"reason":"No reviewed prediction has met all validation rules"}
    x=dict(r); x["match"]=x.pop("home")+" — "+x.pop("away"); x["odds"]=str(x["odds"]); x["probability"]=f'{x["probability"]*100:.1f}%'; x["reason"]=x.pop("rationale")
    return x

@app.get("/api/predictions")
def predictions(limit:int=30):
    c=conn(); rows=c.execute("SELECT * FROM predictions ORDER BY prediction_date DESC LIMIT ?",(min(max(limit,1),100),)).fetchall(); c.close()
    return {"predictions":[dict(r) for r in rows]}

@app.post("/api/admin/matches",dependencies=[Depends(admin)])
def put_match(m:MatchIn):
    c=conn(); c.execute("INSERT OR REPLACE INTO matches VALUES(?,?,?,?,?,?,?)",(m.id,m.game_date,m.home,m.away,m.status,json.dumps(m.raw,ensure_ascii=False),datetime.now(timezone.utc).isoformat())); c.commit(); c.close()
    return {"saved":True,"id":m.id}

@app.post("/api/admin/odds",dependencies=[Depends(admin)])
def put_odds(o:OddsIn):
    c=conn()
    if not c.execute("SELECT 1 FROM matches WHERE id=?",(o.match_id,)).fetchone(): c.close(); raise HTTPException(404,"Unknown match")
    c.execute("INSERT INTO odds(match_id,bookmaker,market,selection,line,price,captured_at) VALUES(?,?,?,?,?,?,?)",(o.match_id,o.bookmaker,o.market,o.selection,o.line,o.price,datetime.now(timezone.utc).isoformat())); c.commit(); c.close()
    return {"saved":True}

@app.post("/api/admin/evidence",dependencies=[Depends(admin)])
def put_evidence(e:EvidenceIn):
    c=conn(); c.execute("INSERT INTO evidence(match_id,kind,subject,value,source,captured_at) VALUES(?,?,?,?,?,?)",(e.match_id,e.kind,e.subject,e.value,e.source,datetime.now(timezone.utc).isoformat())); c.commit(); c.close()
    return {"saved":True}

@app.post("/api/admin/predictions",dependencies=[Depends(admin)])
def put_prediction(p:PredictionIn):
    c=conn()
    m=c.execute("SELECT * FROM matches WHERE id=?",(p.match_id,)).fetchone()
    if not m: c.close(); raise HTTPException(404,"Unknown match")
    # Positive expected value is mandatory; no bet is published when the price is not above fair value.
    ev=p.probability*p.odds-1
    if ev<=0: c.close(); raise HTTPException(422,"Expected value must be positive")
    day=datetime.now(TZ).date().isoformat()
    try:
        c.execute("INSERT INTO predictions(prediction_date,match_id,home,away,market,selection,odds,probability,ev,rationale,risks,status,model_version,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (day,p.match_id,m["home"],m["away"],p.market,p.selection,p.odds,p.probability,ev,p.rationale,p.risks,"pending",p.model_version,datetime.now(timezone.utc).isoformat()))
        c.commit()
    except sqlite3.IntegrityError: c.close(); raise HTTPException(409,"A prediction for today already exists")
    c.close(); return {"saved":True,"expected_value":round(ev,4),"date":day}

@app.post("/api/admin/results/{match_id}",dependencies=[Depends(admin)])
def put_result(match_id:str,home_score:int,away_score:int,final_status:str="finished"):
    c=conn()
    c.execute("INSERT OR REPLACE INTO results VALUES(?,?,?,?,?)",(match_id,home_score,away_score,final_status,datetime.now(timezone.utc).isoformat()))
    c.execute("UPDATE predictions SET status=? WHERE match_id=?",("won" if final_status=="finished" else final_status,match_id))
    c.commit(); c.close(); return {"saved":True}

@app.get("/api/stats")
def stats():
    c=conn()
    rows=c.execute("SELECT p.*,r.home_score,r.away_score,r.final_status FROM predictions p LEFT JOIN results r ON p.match_id=r.match_id").fetchall()
    c.close()
    settled=[r for r in rows if r["final_status"]=="finished"]
    won=sum(1 for r in settled if r["status"]=="won")
    pnl=sum((r["odds"]-1 if r["status"]=="won" else -1) for r in settled)
    brier=sum((r["probability"]-(1 if r["status"]=="won" else 0))**2 for r in settled)/len(settled) if settled else None
    return {"predictions":len(rows),"settled":len(settled),"wins":won,"losses":len(settled)-won,"win_rate":won/len(settled) if settled else None,"roi":pnl/len(settled) if settled else None,"brier_score":brier,"note":"CLV and log-loss require closing odds and calibrated probability records; not reported until available."}

@app.post("/api/refresh",dependencies=[Depends(admin)])
async def refresh():
    # The official Webcaster endpoint is a schedule/statistics source. Odds and verified lineup/injury evidence
    # are not inferred from it; those require configured licensed feeds or reviewed admin submissions.
    season=datetime.now(TZ).year+(1 if datetime.now(TZ).month>=7 else 0)
    url=f"https://khl.api.webcaster.pro/api/khl_mobile/events_v2.json?season={season}&stage=regular&page=1&locale=ru"
    try:
        async with httpx.AsyncClient(timeout=20,headers={"User-Agent":"KeshaKHL/1.0"}) as client:
            response=await client.get(url); response.raise_for_status(); data=response.json()
    except Exception as e:
        raise HTTPException(502,f"KHL schedule source unavailable: {type(e).__name__}")
    # Keep raw source payload for adapter mapping; never fabricate team or score fields.
    c=conn(); c.execute("INSERT INTO audit(action,payload,created_at) VALUES(?,?,?)",("schedule_fetch",json.dumps(data,ensure_ascii=False)[:500000],datetime.now(timezone.utc).isoformat())); c.commit(); c.close()
    return {"fetched":True,"source":"KHL Webcaster","payload_type":type(data).__name__,"message":"Source response archived. Schedule field mapping is intentionally not guessed; configure adapter for the current upstream schema."}
