from fastapi.testclient import TestClient
import os, tempfile
os.environ["DATABASE_PATH"]=tempfile.mktemp(suffix=".db")
os.environ["ADMIN_TOKEN"]="test-secret"
from main import app
client=TestClient(app)
def test_health():
    assert client.get("/health").json()["ok"] is True
def test_today_shape():
    assert "matches" in client.get("/api/today").json()
def test_no_fake_prediction():
    assert client.get("/api/prediction/latest").json()["empty"] is True
def test_admin_token_required():
    r=client.post("/api/admin/matches",json={"id":"g1","game_date":"2026-12-03","home":"A","away":"B"})
    assert r.status_code==401
def test_odds_limits():
    r=client.post("/api/admin/predictions",headers={"X-Admin-Token":"test-secret"},json={"match_id":"x","market":"moneyline","selection":"home","odds":1.5,"probability":0.8,"rationale":"This is a reviewed reason with enough detail."})
    assert r.status_code==422

def test_result_requires_explicit_settlement():
    r=client.post("/api/admin/results/g1?home_score=2&away_score=1",headers={"X-Admin-Token":"test-secret"})
    assert r.status_code==422

def test_settlement_is_not_assumed_from_final_score():
    client.post("/api/admin/matches",headers={"X-Admin-Token":"test-secret"},json={"id":"g2","game_date":"2026-12-03","home":"A","away":"B"})
    client.post("/api/admin/predictions",headers={"X-Admin-Token":"test-secret"},json={"match_id":"g2","market":"winner","selection":"home","odds":2.0,"probability":0.6,"rationale":"Reviewed prediction with a sufficiently detailed rationale."})
    r=client.post("/api/admin/results/g2?home_score=3&away_score=1&final_status=lost",headers={"X-Admin-Token":"test-secret"})
    assert r.status_code==200
    assert r.json()["settlement"]=="lost"
    assert client.get("/api/stats").json()["losses"]==1

def test_best_odds_compares_books_for_same_outcome():
    client.post("/api/admin/matches",headers={"X-Admin-Token":"test-secret"},json={"id":"odds-g1","game_date":"2026-12-03","home":"A","away":"B"})
    for book,price in [("Book A",1.91),("Book B",2.05)]:
        r=client.post("/api/admin/odds",headers={"X-Admin-Token":"test-secret"},json={"match_id":"odds-g1","bookmaker":book,"market":"moneyline","selection":"home","price":price})
        assert r.status_code==200
    data=client.get("/api/odds/best?match_id=odds-g1").json()["quotes"]
    assert len(data)==1
    assert data[0]["bookmaker"]=="Book B"
    assert data[0]["price"]==2.05


def test_best_odds_does_not_mix_markets():
    client.post("/api/admin/matches",headers={"X-Admin-Token":"test-secret"},json={"id":"odds-g2","game_date":"2026-12-03","home":"A","away":"B"})
    for market,selection,price in [("moneyline","home",2.0),("total","under",2.1)]:
        client.post("/api/admin/odds",headers={"X-Admin-Token":"test-secret"},json={"match_id":"odds-g2","bookmaker":"Book","market":market,"selection":selection,"price":price})
    data=client.get("/api/odds/best?match_id=odds-g2").json()["quotes"]
    assert len(data)==2

def test_match_research_records_are_saved_and_returned():
    headers={"X-Admin-Token":"test-secret"}
    client.post("/api/admin/matches",headers=headers,json={"id":"research-1","game_date":"2026-12-03","home":"Home","away":"Away"})
    saved=client.post("/api/admin/research",headers=headers,json={
        "match_id":"research-1","category":"goalie","subject":"Home starting goalie",
        "payload":{"name":"Example Goalie","status":"confirmed"},
        "source":"official club announcement","source_url":"https://example.com/news"
    })
    assert saved.status_code==200
    data=client.get("/api/matches/research-1/research?category=goalie").json()
    assert len(data["items"])==1
    assert data["items"][0]["payload"]["status"]=="confirmed"
    assert data["items"][0]["source"]=="official club announcement"


def test_research_rejects_unknown_match():
    r=client.post("/api/admin/research",headers={"X-Admin-Token":"test-secret"},json={
        "match_id":"missing","category":"injury","subject":"Player",
        "payload":{"status":"out"},"source":"test"
    })
    assert r.status_code==404


def test_source_catalog_is_explicit_about_connection_status():
    data=client.get('/api/sources/catalog').json()
    names={item['name'] for item in data['sources']}
    assert {'KHL official','Legalbet','Liveresult','Leon','NetBet','Sports.ru','Sportbox','AllHockey','Championat'} <= names
    assert all(item['adapter_status']=='catalogued_not_connected' for item in data['sources'])
