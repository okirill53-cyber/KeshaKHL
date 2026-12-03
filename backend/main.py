import os, json, sqlite3, math, secrets
from datetime import datetime, date, timezone
from zoneinfo import ZoneInfo
from typing import Optional, Literal
import httpx
from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from source_registry import list_sources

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
    CREATE TABLE IF NOT EXISTS research(id INTEGER PRIMARY KEY AUTOINCREMENT, match_id TEXT NOT NULL, category TEXT NOT NULL, subject TEXT NOT NULL, payload TEXT NOT NULL, source TEXT NOT NULL, source_url TEXT, captured_at TEXT NOT NULL, UNIQUE(match_id,category,subject,source,captured_at));
    CREATE INDEX IF NOT EXISTS idx_research_match ON research(match_id,category,captured_at DESC);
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
class ResearchIn(BaseModel):
    match_id:str
    category:Literal["standings","form","h2h","roster","lineup","injury","suspension","goalie","team_stats","player_stats","special_teams","shots","coach","travel","fatigue","news","weather","other"]
    subject:str=Field(min_length=1,max_length=200)
    payload:dict
    source:str=Field(min_length=1,max_length=200)
    source_url:Optional[str]=None
    captured_at:Optional[str]=None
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

@app.get("/api/odds/best")
def best_odds(match_id:Optional[str]=None,max_age_seconds:int=300):
    """Best fresh quote per exact market/selection/line; stale prices are excluded."""
    max_age_seconds=min(max(max_age_seconds,1),3600)
    c=conn()
    if match_id:
        rows=c.execute("SELECT * FROM odds WHERE match_id=? ORDER BY captured_at DESC",(match_id,)).fetchall()
    else:
        rows=c.execute("SELECT * FROM odds ORDER BY captured_at DESC LIMIT 5000").fetchall()
    c.close()
    now=datetime.now(timezone.utc)
    best={}
    for row in rows:
        item=dict(row)
        try:
            captured=datetime.fromisoformat(item["captured_at"].replace("Z","+00:00"))
            if captured.tzinfo is None: captured=captured.replace(tzinfo=timezone.utc)
            age=(now-captured.astimezone(timezone.utc)).total_seconds()
        except Exception:
            continue
        if age< -30 or age>max_age_seconds: continue
        key=(item["match_id"],item["market"],item["selection"],item["line"])
        old=best.get(key)
        if old is None or item["price"]>old["price"]:
            item["age_seconds"]=max(0,int(age))
            best[key]=item
    return {"quotes":list(best.values()),"max_age_seconds":max_age_seconds,
            "note":"Only exact market, selection and line matches are compared. Old quotes are omitted."}

@app.get("/api/odds/history/{match_id}")
def odds_history(match_id:str,limit:int=200):
    c=conn()
    rows=c.execute("SELECT * FROM odds WHERE match_id=? ORDER BY captured_at DESC LIMIT ?",
                   (match_id,min(max(limit,1),1000))).fetchall()
    c.close()
    return {"match_id":match_id,"quotes":[dict(r) for r in rows]}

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

@app.post("/api/admin/research",dependencies=[Depends(admin)])
def put_research(item:ResearchIn):
    c=conn()
    if not c.execute("SELECT 1 FROM matches WHERE id=?",(item.match_id,)).fetchone():
        c.close(); raise HTTPException(404,"Unknown match")
    stamp=item.captured_at or datetime.now(timezone.utc).isoformat()
    try:
        parsed=datetime.fromisoformat(stamp.replace("Z","+00:00"))
        if parsed.tzinfo is None: parsed=parsed.replace(tzinfo=timezone.utc)
        stamp=parsed.astimezone(timezone.utc).isoformat()
    except Exception:
        c.close(); raise HTTPException(422,"captured_at must be ISO-8601")
    c.execute("INSERT OR IGNORE INTO research(match_id,category,subject,payload,source,source_url,captured_at) VALUES(?,?,?,?,?,?,?)",
        (item.match_id,item.category,item.subject,json.dumps(item.payload,ensure_ascii=False),item.source,item.source_url,stamp))
    c.commit(); c.close()
    return {"saved":True,"match_id":item.match_id,"category":item.category,"source":item.source,"captured_at":stamp}

@app.get("/api/matches/{match_id}/research")
def get_match_research(match_id:str,category:Optional[str]=None):
    c=conn()
    if not c.execute("SELECT 1 FROM matches WHERE id=?",(match_id,)).fetchone():
        c.close(); raise HTTPException(404,"Unknown match")
    q="SELECT * FROM research WHERE match_id=?"; args=[match_id]
    if category: q+=" AND category=?"; args.append(category)
    q+=" ORDER BY captured_at DESC"
    rows=c.execute(q,args).fetchall(); c.close()
    return {"match_id":match_id,"items":[{**dict(r),"payload":json.loads(r["payload"])} for r in rows]}

@app.get("/api/sources/catalog")
def sources_catalog():
    """Configured source inventory; does not imply live connectivity."""
    return {"sources": list_sources(), "note": "Catalog only. Check /api/sources/status for sources that have actually delivered records."}


@app.get("/api/sources/status")
def sources_status():
    c=conn()
    rows=c.execute("SELECT source,category,MAX(captured_at) AS last_seen,COUNT(*) AS records FROM research GROUP BY source,category ORDER BY source,category").fetchall()
    odds=c.execute("SELECT bookmaker,MAX(captured_at) AS last_seen,COUNT(*) AS quotes FROM odds GROUP BY bookmaker ORDER BY bookmaker").fetchall()
    c.close()
    return {"research_sources":[dict(r) for r in rows],"bookmakers":[dict(r) for r in odds],
            "note":"This reports sources that have actually delivered data; configured or planned providers are not shown as connected."}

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
def put_result(match_id:str,home_score:int,away_score:int,final_status:Literal["won","lost","void"]):
    # Settlement is explicit: a match finishing does not automatically mean a prediction won.
    c=conn()
    if not c.execute("SELECT 1 FROM matches WHERE id=?",(match_id,)).fetchone():
        c.close(); raise HTTPException(404,"Unknown match")
    c.execute("INSERT OR REPLACE INTO results VALUES(?,?,?,?,?)",(match_id,home_score,away_score,final_status,datetime.now(timezone.utc).isoformat()))
    c.execute("UPDATE predictions SET status=? WHERE match_id=?",(final_status,match_id))
    c.commit(); c.close(); return {"saved":True,"settlement":final_status}

@app.get("/api/stats")
def stats():
    c=conn()
    rows=c.execute("SELECT p.*,r.home_score,r.away_score,r.final_status FROM predictions p LEFT JOIN results r ON p.match_id=r.match_id").fetchall()
    c.close()
    settled=[r for r in rows if r["final_status"] in ("won","lost","void")]
    decisive=[r for r in settled if r["final_status"] in ("won","lost")]
    won=sum(1 for r in settled if r["final_status"]=="won")
    lost=sum(1 for r in settled if r["final_status"]=="lost")
    pnl=sum((r["odds"]-1 if r["final_status"]=="won" else -1 if r["final_status"]=="lost" else 0) for r in settled)
    brier=sum((r["probability"]-(1 if r["final_status"]=="won" else 0))**2 for r in decisive)/len(decisive) if decisive else None
    return {"predictions":len(rows),"settled":len(settled),"wins":won,"losses":lost,"void":len(settled)-len(decisive),"win_rate":won/len(decisive) if decisive else None,"roi":pnl/len(settled) if settled else None,"brier_score":brier,"note":"Settlements must be entered explicitly as won/lost/void. CLV and log-loss require closing odds and calibrated probability records."}

@app.post("/api/refresh",dependencies=[Depends(admin)])
async def refresh():
    # Official Webcaster schedule feed; fields mapped from the documented response schema.
    season=datetime.now(TZ).year+(1 if datetime.now(TZ).month>=7 else 0)
    saved=0; pages=0; errors=[]
    async with httpx.AsyncClient(timeout=25,headers={"User-Agent":"KeshaKHL/1.0","Accept":"application/json"}) as client:
        for page in range(1,31):
            url="https://khl.api.webcaster.pro/api/khl_mobile/events_v2.json"
            try:
                response=await client.get(url,params={"season":season,"stage":"regular","page":page,"locale":"ru"})
                response.raise_for_status()
                payload=response.json()
            except Exception as e:
                errors.append("page "+str(page)+": "+type(e).__name__)
                break
            if isinstance(payload,list):
                rows=payload
            elif isinstance(payload,dict):
                rows=payload.get("data",payload.get("events",payload.get("items",[])))
                if isinstance(rows,dict): rows=rows.get("items",[])
            else:
                rows=[]
            if not rows: break
            pages+=1
            c=conn()
            for item in rows:
                if not isinstance(item,dict): continue
                gid=item.get("id") or item.get("khl_id") or item.get("match_id")
                ta=item.get("team_a") if isinstance(item.get("team_a"),dict) else {}
                tb=item.get("team_b") if isinstance(item.get("team_b"),dict) else {}
                home=item.get("team_a_name") or ta.get("name")
                away=item.get("team_b_name") or tb.get("name")
                start=item.get("event_start_at") or item.get("start_at")
                if not gid or not home or not away or not start: continue
                try:
                    game_date=datetime.fromtimestamp(float(start)/1000,tz=timezone.utc).astimezone(TZ).isoformat()
                except Exception:
                    continue
                state=str(item.get("game_state_key") or item.get("status") or "scheduled")
                c.execute("INSERT OR REPLACE INTO matches(id,game_date,home,away,status,raw,updated_at) VALUES(?,?,?,?,?,?,?)",
                    (str(gid),game_date,str(home),str(away),state,json.dumps(item,ensure_ascii=False),datetime.now(timezone.utc).isoformat()))
                saved+=1
            c.commit()
            c.close()
            if len(rows)<16: break
    c=conn()
    c.execute("INSERT INTO audit(action,payload,created_at) VALUES(?,?,?)",("schedule_refresh",json.dumps({"season":season,"pages":pages,"saved":saved,"errors":errors},ensure_ascii=False),datetime.now(timezone.utc).isoformat()))
    c.commit()
    c.close()
    if pages==0: raise HTTPException(502,"KHL Webcaster returned no usable schedule pages: "+"; ".join(errors))
    return {"fetched":True,"source":"KHL Webcaster","season":season,"pages":pages,"matches_saved":saved,"warnings":errors,
            "note":"Odds, injuries and confirmed starting goalies are not guessed; configure licensed feeds or submit verified source data."}
