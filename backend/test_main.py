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
