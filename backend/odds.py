"""Multi-bookmaker odds normalization and best-price selection.

Provider adapters must only return prices obtained from an authorized, documented feed.
This module deliberately does not scrape bookmaker pages or invent missing prices.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Iterable, Optional


@dataclass(frozen=True)
class OddsQuote:
    event_id: str
    home: str
    away: str
    market: str
    selection: str
    line: Optional[float]
    odds: float
    bookmaker: str
    source: str
    captured_at: datetime
    url: Optional[str] = None

    @classmethod
    def from_dict(cls, raw: dict) -> "OddsQuote":
        stamp = raw.get("captured_at")
        if isinstance(stamp, datetime):
            captured = stamp
        elif stamp:
            captured = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        else:
            raise ValueError("captured_at is required")
        if captured.tzinfo is None:
            captured = captured.replace(tzinfo=timezone.utc)
        quote = cls(
            event_id=str(raw["event_id"]).strip(),
            home=str(raw["home"]).strip(),
            away=str(raw["away"]).strip(),
            market=str(raw["market"]).strip().lower(),
            selection=str(raw["selection"]).strip().lower(),
            line=float(raw["line"]) if raw.get("line") is not None else None,
            odds=float(raw["odds"]),
            bookmaker=str(raw["bookmaker"]).strip(),
            source=str(raw["source"]).strip(),
            captured_at=captured.astimezone(timezone.utc),
            url=str(raw["url"]) if raw.get("url") else None,
        )
        if not all((quote.event_id, quote.home, quote.away, quote.market,
                    quote.selection, quote.bookmaker, quote.source)):
            raise ValueError("quote identity fields cannot be blank")
        if not (1.01 <= quote.odds <= 1000):
            raise ValueError("odds outside accepted range")
        return quote


def market_key(q: OddsQuote) -> tuple:
    """Only directly comparable selections/lines share a key."""
    return (q.event_id, q.market, q.selection, q.line)


def best_quotes(
    quotes: Iterable[OddsQuote],
    *,
    now: Optional[datetime] = None,
    max_age_seconds: int = 300,
) -> list[dict]:
    """Return best fresh price for each exact event/market/selection/line."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)
    chosen: dict[tuple, OddsQuote] = {}
    for q in quotes:
        age = (now - q.captured_at).total_seconds()
        if age < -30 or age > max_age_seconds:
            continue
        key = market_key(q)
        current = chosen.get(key)
        if current is None or (q.odds, q.captured_at) > (current.odds, current.captured_at):
            chosen[key] = q
    result = []
    for q in chosen.values():
        item = asdict(q)
        item["captured_at"] = q.captured_at.isoformat()
        item["age_seconds"] = max(0, int((now - q.captured_at).total_seconds()))
        result.append(item)
    return sorted(result, key=lambda x: (x["event_id"], x["market"], x["selection"], x["line"] or 0))


def calculate_ev(probability: float, odds: float) -> float:
    if not 0 < probability < 1:
        raise ValueError("probability must be between 0 and 1")
    if odds <= 1:
        raise ValueError("odds must be greater than 1")
    return probability * odds - 1
