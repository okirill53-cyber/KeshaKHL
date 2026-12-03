#!/usr/bin/env python3
"""Fetch public KHL Webcaster datasets and publish read-only JSON snapshots.

The API is keyless. This job stores source snapshots and timestamps; it does
not infer injuries or betting odds from missing fields.
"""
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Yekaterinburg")
OUT = Path("docs/api")
BASE = "https://khl.api.webcaster.pro/api/khl_mobile"
HEADERS = {
    "User-Agent": "KeshaKHL-GitHubActions/1.0 (+https://github.com/okirill53-cyber/KeshaKHL)",
    "Accept": "application/json",
}


def fetch_json(path: str, params: dict | None = None):
    url = f"{BASE}/{path}"
    if params:
        url += "?" + urlencode(params, doseq=True)
    req = Request(url, headers=HEADERS)
    with urlopen(req, timeout=40) as response:
        return json.load(response)


def rows_from(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("data", "events", "items", "players", "teams", "tables", "leaders"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
            if isinstance(value, dict):
                nested = rows_from(value)
                if nested:
                    return nested
    return []


def first(*values):
    return next((v for v in values if v not in (None, "")), None)


def normalize_match(wrapped):
    item = wrapped.get("event") if isinstance(wrapped.get("event"), dict) else wrapped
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
        if raw > 10_000_000_000:
            raw /= 1000
        kickoff = datetime.fromtimestamp(raw, timezone.utc).astimezone(TZ)
    except (TypeError, ValueError, OverflowError):
        return None
    return {
        "id": str(gid), "date": kickoff.isoformat(),
        "home": str(home), "away": str(away),
        "name": f"{home} — {away}",
        "status": str(first(item.get("game_state_key"), item.get("status"), "scheduled")),
        "raw": item,
    }


def write_json(name, data):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(
        json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )


def fetch_schedule(season):
    all_matches = {}
    pages = 0
    seen_page_signatures = set()
    for page in range(1, 101):
        payload = fetch_json("events_v2.json", {
            "season": season, "stage": "regular", "page": page, "locale": "ru"
        })
        rows = rows_from(payload)
        if not rows:
            break
        signature = tuple(
            str(first((row.get("event") or row).get("id"),
                      (row.get("event") or row).get("khl_id")))
            for row in rows if isinstance(row, dict)
        )
        if signature and signature in seen_page_signatures:
            print(f"WARNING: schedule pagination repeated page data at page {page}; stopping safely")
            break
        if signature:
            seen_page_signatures.add(signature)
        pages += 1
        for wrapped in rows:
            if not isinstance(wrapped, dict):
                continue
            match = normalize_match(wrapped)
            if match:
                all_matches[match["id"]] = match
        if len(rows) < 16:
            break
    else:
        raise RuntimeError("Schedule pagination exceeded 100 pages; refusing a possibly incomplete snapshot.")
    matches = sorted(all_matches.values(), key=lambda x: x["date"])
    if not matches:
        raise RuntimeError("Webcaster returned no recognizable schedule; refusing to publish empty matches.")
    return matches, pages


def main():
    now = datetime.now(TZ)
    season = now.year + (1 if now.month >= 7 else 0)
    stamp = now.isoformat()
    matches, pages = fetch_schedule(season)
    today = now.date().isoformat()
    public_matches = [{k: v for k, v in m.items() if k != "raw"} for m in matches]
    write_json("matches.json", {
        "updated_at": stamp, "source": "KHL Webcaster events_v2", "season": season,
        "count": len(public_matches), "matches": public_matches,
    })
    write_json("today.json", {
        "date": today, "updated_at": stamp,
        "matches": [m for m in public_matches if m["date"][:10] == today],
    })

    # Additional independent datasets. Failure of an optional feed is recorded
    # without discarding a valid schedule snapshot.
    feeds = {
        "tables": ("tables_v2.json", {"locale": "ru"}),
        "teams": ("teams_v2.json", {"season": season, "stage": "regular", "locale": "ru"}),
        "players": ("players_v2.json", {"season": season, "stage": "regular", "locale": "ru"}),
        "players-current": ("players_v2_light.json", {"locale": "ru"}),
        "leaders": ("leaders_v2.json", {"season": season, "stage": "regular", "locale": "ru"}),
    }
    feed_status = []
    for name, (path, params) in feeds.items():
        try:
            payload = fetch_json(path, params)
            count = len(rows_from(payload))
            if not isinstance(payload, (dict, list)):
                raise ValueError("Unexpected JSON root type")
            write_json(f"{name}.json", {
                "updated_at": stamp, "source": f"KHL Webcaster {path}",
                "record_count": count, "data": payload,
            })
            feed_status.append({
                "name": name, "status": "ok", "record_count": count,
                "updated_at": stamp, "endpoint": f"{BASE}/{path}",
            })
            print(f"{name}: fetched {count} records")
        except Exception as exc:
            feed_status.append({
                "name": name, "status": "error", "updated_at": stamp,
                "endpoint": f"{BASE}/{path}", "error": str(exc)[:500],
            })
            print(f"WARNING: {name} feed failed: {exc}")


    # Detailed game cards contain rosters, starting fives and box-score data.
    # Fetch a bounded window to avoid excessive calls to the public endpoint.
    try:
        now_epoch = now.timestamp()
        completed = []
        upcoming = []
        for match in matches:
            raw = match.get("raw") or {}
            start = raw.get("event_start_at") or raw.get("start_at")
            try:
                start_epoch = float(start)
                if start_epoch > 10_000_000_000:
                    start_epoch /= 1000
            except (TypeError, ValueError):
                continue
            if start_epoch < now_epoch:
                completed.append((start_epoch, raw))
            else:
                upcoming.append((start_epoch, raw))
        selected = [x[1] for x in sorted(completed, key=lambda x: x[0], reverse=True)[:10]]
        selected += [x[1] for x in sorted(upcoming, key=lambda x: x[0])[:20]]
        details = []
        detail_errors = []
        for index, event in enumerate(selected):
            event_id = first(event.get("id"), event.get("khl_id"))
            if not event_id:
                continue
            try:
                payload = fetch_json("event_v2.json", {"id": event_id, "locale": "ru"})
                details.append({"event_id": str(event_id), "data": payload})
            except Exception as exc:
                detail_errors.append({"event_id": str(event_id), "error": str(exc)[:300]})
            if index < len(selected) - 1:
                time.sleep(1)
        write_json("event-details.json", {
            "updated_at": stamp,
            "source": "KHL Webcaster event_v2",
            "requested": len(selected),
            "record_count": len(details),
            "errors": detail_errors,
            "events": details,
        })
        feed_status.append({
            "name": "event details / rosters / box scores",
            "status": "ok" if details else "error",
            "record_count": len(details),
            "requested": len(selected),
            "updated_at": stamp,
            "endpoint": f"{BASE}/event_v2.json",
            **({"errors": detail_errors[:5]} if detail_errors else {}),
        })
        print(f"event details: fetched {len(details)}/{len(selected)}")
    except Exception as exc:
        feed_status.append({
            "name": "event details / rosters / box scores",
            "status": "error", "updated_at": stamp,
            "error": str(exc)[:500],
        })
        print(f"WARNING: event details failed: {exc}")

    write_json("sources-status.json", {
        "updated_at": stamp,
        "sources": [
            {"name": "KHL Webcaster schedule", "status": "ok",
             "record_count": len(public_matches), "pages": pages},
            *feed_status,
            {"name": "Legalbet", "status": "catalogued_not_connected"},
            {"name": "Liveresult", "status": "catalogued_not_connected"},
            {"name": "Leon", "status": "catalogued_not_connected"},
            {"name": "NetBet", "status": "catalogued_not_connected"},
            {"name": "Championat", "status": "catalogued_not_connected"},
            {"name": "Sportbox", "status": "catalogued_not_connected"},
            {"name": "AllHockey", "status": "catalogued_not_connected"},
            {"name": "Sports.ru", "status": "catalogued_not_connected"},
            {"name": "Official club publications", "status": "catalogued_not_connected"},
        ],
    })
    # No prediction or stats are fabricated while odds and model validation
    # feeds are not connected.
    write_json("prediction-latest.json", {
        "empty": True, "reason": "No verified prediction has been published."
    })
    write_json("stats.json", {
        "predictions": 0, "settled": 0, "wins": 0, "losses": 0,
        "void": 0, "win_rate": None, "roi": None, "brier_score": None,
        "note": "No prediction settlements have been recorded.",
    })
    print(f"Published {len(public_matches)} matches; {len(today_matches := [m for m in public_matches if m['date'][:10] == today])} today; {pages} pages.")


if __name__ == "__main__":
    main()
