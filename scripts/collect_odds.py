#!/usr/bin/env python3
"""Collect prematch KHL odds from Odds Data API (Bet365 feed).

Requires ODDS_DATA_API_TOKEN. This provider is a separate paid data service;
it is not a Russian bookmaker and must not be presented as one.
"""
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE = "https://api.odds-data-api.com"
SPORT_ID = 17
KHL_LEAGUE_ID = "10037110"
OUT = Path("docs/api")


def api_get(path, params, token):
    query = urlencode({**params, "token": token})
    req = Request(
        f"{BASE}{path}?{query}",
        headers={"Accept": "application/json", "User-Agent": "KeshaKHL/1.0"},
    )
    with urlopen(req, timeout=25) as response:
        payload = json.load(response)
    if payload.get("success") != 1:
        raise RuntimeError(f"Odds Data API error: {payload.get('error', 'unknown')}")
    return payload


def parse_line(name):
    match = re.search(r"([+-]?\d+(?:\.\d+)?)", str(name))
    return float(match.group(1)) if match else None


def normalize_event(event, fetched_at):
    """Flatten Bet365's nested market groups without guessing missing fields."""
    home = (event.get("home") or {}).get("name")
    away = (event.get("away") or {}).get("name")
    event_id = event.get("our_event_id") or event.get("id")
    fi = event.get("id")
    if not all((home, away, event_id, fi)):
        return []
    if str(event.get("time_status", "0")) != "0":
        return []

    quotes = []
    sections = ("main", "asian_lines", "goals", "half")
    for section_name in sections:
        section = event.get(section_name) or {}
        markets = section.get("sp") or {}
        if not isinstance(markets, dict):
            continue
        for market_key, market in markets.items():
            if not isinstance(market, dict):
                continue
            market_name = str(market.get("name") or market_key).strip()
            for outcome in market.get("odds") or []:
                if not isinstance(outcome, dict):
                    continue
                try:
                    price = float(outcome.get("odds"))
                except (TypeError, ValueError):
                    continue
                selection = str(outcome.get("name") or "").strip()
                if not selection or price <= 1:
                    continue
                quotes.append({
                    "event_id": str(event_id),
                    "fixture_id": str(fi),
                    "home": str(home),
                    "away": str(away),
                    "market": market_name,
                    "market_key": str(market_key),
                    "section": section_name,
                    "selection": selection,
                    "line": parse_line(selection),
                    "odds": price,
                    "bookmaker": "Bet365",
                    "provider": "Odds Data API",
                    "source": "https://odds-data-api.com/sports/ice-hockey",
                    "captured_at": fetched_at,
                    "provider_updated_at": section.get("updated_at"),
                    "event_start_epoch": event.get("time"),
                    "is_live": False,
                })
    return quotes


def main():
    token = os.environ.get("ODDS_DATA_API_TOKEN", "").strip()
    if not token:
        print("ODDS_DATA_API_TOKEN is not configured; odds collection skipped.")
        return 0

    now = datetime.now(timezone.utc)
    fetched_at = now.isoformat()
    day = now.strftime("%Y%m%d")
    upcoming = api_get("/v1/bet365/upcoming", {
        "sport_id": SPORT_ID,
        "league_id": KHL_LEAGUE_ID,
        "day": day,
        "page": 1,
    }, token)

    events = upcoming.get("results") or []
    pager = upcoming.get("pager") or {}
    total_pages = min(int(pager.get("total_pages") or 1), 100)
    for page in range(2, total_pages + 1):
        next_page = api_get("/v1/bet365/upcoming", {
            "sport_id": SPORT_ID, "league_id": KHL_LEAGUE_ID,
            "day": day, "page": page,
        }, token)
        events.extend(next_page.get("results") or [])

    all_quotes = []
    failures = []
    for index, event in enumerate(events):
        if str(event.get("time_status", "0")) != "0":
            continue
        fi = event.get("id")
        if not fi:
            continue
        try:
            payload = api_get("/v4/bet365/prematch", {"FI": str(fi)}, token)
            for record in payload.get("results") or []:
                all_quotes.extend(normalize_event({**event, **record}, fetched_at))
        except Exception as exc:
            failures.append({"fixture_id": str(fi), "error": str(exc)[:250]})
        # Stay comfortably below typical provider request limits.
        if index and index % 8 == 0:
            time.sleep(1)

    OUT.mkdir(parents=True, exist_ok=True)
    output = {
        "updated_at": fetched_at,
        "provider": "Odds Data API",
        "bookmaker": "Bet365",
        "league": "KHL",
        "league_id": KHL_LEAGUE_ID,
        "prematch_only": True,
        "count": len(all_quotes),
        "quotes": all_quotes,
        "failures": failures,
        "note": "Bet365 prices only. Not a Russian bookmaker. Quotes are snapshots, not a recommendation.",
    }
    (OUT / "odds.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Collected {len(all_quotes)} prematch Bet365 quotes from {len(events)} KHL fixtures; failures={len(failures)}")
    if failures:
        print(json.dumps(failures[:10], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
