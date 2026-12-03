#!/usr/bin/env python3
"""Build the public, read-only JSON data served by GitHub Pages."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import urllib.request

TZ = ZoneInfo("Asia/Yekaterinburg")
OUT = Path("docs/api")
BASE = "https://khl.api.webcaster.pro/api/khl_mobile/events_v2.json"

def fetch_page(season: int, page: int):
    url = f"{BASE}?season={season}&stage=regular&page={page}&locale=en"
    req = urllib.request.Request(url, headers={
        "User-Agent": "KeshaKHL-GitHubActions/1.0",
        "Accept": "application/json",
    })
    with urllib.request.urlopen(req, timeout=30) as response:
        payload = json.load(response)
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        rows = payload.get("data", payload.get("events", payload.get("items", [])))
        if isinstance(rows, dict):
            rows = rows.get("items", [])
        return rows if isinstance(rows, list) else []
    return []

def first(*values):
    return next((v for v in values if v not in (None, "")), None)

def normalize(item):
    team_a = item.get("team_a") if isinstance(item.get("team_a"), dict) else {}
    team_b = item.get("team_b") if isinstance(item.get("team_b"), dict) else {}
    gid = first(item.get("id"), item.get("khl_id"), item.get("match_id"))
    home = first(item.get("team_a_name"), team_a.get("name"))
    away = first(item.get("team_b_name"), team_b.get("name"))
    start = first(item.get("event_start_at"), item.get("start_at"))
    if not all((gid, home, away, start)):
        return None
    try:
        raw = float(start)
        # Webcaster timestamps are normally milliseconds; accept seconds too.
        if raw > 10_000_000_000:
            raw /= 1000
        kickoff = datetime.fromtimestamp(raw, timezone.utc).astimezone(TZ)
    except (TypeError, ValueError, OverflowError):
        return None
    return {
        "id": str(gid),
        "date": kickoff.isoformat(),
        "home": str(home),
        "away": str(away),
        "name": f"{home} — {away}",
        "status": str(first(item.get("game_state_key"), item.get("status"), "scheduled")),
    }

def write_json(name, data):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

def main():
    now = datetime.now(TZ)
    season = now.year + (1 if now.month >= 7 else 0)
    all_matches = {}
    pages = 0
    for page in range(1, 31):
        rows = fetch_page(season, page)
        if not rows:
            break
        pages += 1
        if page == 1 and rows:
            print('Webcaster sample keys:', sorted(rows[0].keys()) if isinstance(rows[0], dict) else type(rows[0]).__name__)
            if isinstance(rows[0], dict):
                print('Webcaster sample:', json.dumps(rows[0], ensure_ascii=False)[:2500])
        for wrapped in rows:
            if not isinstance(wrapped, dict):
                continue
            item = wrapped.get("event") if isinstance(wrapped.get("event"), dict) else wrapped
            match = normalize(item)
            if match:
                all_matches[match["id"]] = match
        if len(rows) < 16:
            break
    matches = sorted(all_matches.values(), key=lambda x: x["date"])
    if not matches:
        raise RuntimeError("No recognizable schedule matches; inspect the Webcaster sample fields above. Refusing to publish an empty schedule.")
    today = now.date().isoformat()
    today_matches = [m for m in matches if m["date"][:10] == today]
    stamp = now.isoformat()
    write_json("matches.json", {"updated_at": stamp, "season": season, "count": len(matches), "matches": matches})
    write_json("today.json", {"date": today, "updated_at": stamp, "matches": today_matches})
    # Predictions are deliberately empty until odds, research and model validation are integrated.
    write_json("prediction-latest.json", {"empty": True, "reason": "No verified prediction has been published."})
    write_json("stats.json", {
        "predictions": 0, "settled": 0, "wins": 0, "losses": 0,
        "void": 0, "win_rate": None, "roi": None, "brier_score": None,
        "note": "Public schedule mode: no prediction settlements have been recorded.",
    })
    print(f"Published {len(matches)} matches from {pages} pages for season {season}; {len(today_matches)} today.")

if __name__ == "__main__":
    main()
