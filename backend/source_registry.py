"""Catalog of KHL sources identified for KeshaKHL.

This is a source inventory, not a claim that every provider is connected.
Only provider adapters that successfully fetch and normalize data should be
reported as active by /api/sources/status.
"""
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Source:
    name: str
    url: str
    data_types: tuple[str, ...]
    access: Literal["public_web", "public_rest", "bookmaker_web", "club_publication"]
    priority: int
    adapter_status: Literal["connected", "catalogued_not_connected"] = "catalogued_not_connected"
    notes: str = ""


SOURCES = (
    Source(
        "KHL official",
        "https://www.khl.ru/",
        ("schedule", "results", "standings", "official_protocols", "team_stats", "player_stats", "rosters", "news"),
        "public_web", 1,
        notes="Primary source. Existing Webcaster schedule feed is already used by the public schedule workflow.",
    ),
    Source(
        "KHL REST documentation (community-documented)",
        "https://py.sportsdataverse.org/docs/khl/reference/khl_rest",
        ("schedule", "results", "tournament_data"),
        "public_rest", 2,
        notes="Documented khl.ru REST endpoints; validate response schema and permitted use before production ingestion.",
    ),
    Source(
        "Championat",
        "https://www.championat.com/",
        ("news", "match_reports", "statistics", "lineups"),
        "public_web", 3,
        notes="Secondary editorial/statistical source; page availability and extraction method must be tested.",
    ),
    Source(
        "Sportbox",
        "https://www.sportbox.ru/",
        ("standings", "match_protocols", "lineups", "player_stats", "news"),
        "public_web", 3,
        notes="Public KHL tournament tables and match protocols are available.",
    ),
    Source(
        "AllHockey",
        "https://allhockey.ru/",
        ("news", "rosters", "injuries", "team_updates"),
        "public_web", 3,
        notes="Use as a secondary source; verify each report against a club or league publication.",
    ),
    Source(
        "Sports.ru",
        "https://www.sports.ru/hockey/",
        ("schedule", "results", "standings", "lineups", "player_stats", "news"),
        "public_web", 3,
        notes="Public match pages expose lineups and player/match information.",
    ),
    Source(
        "Legalbet",
        "https://legalbet.ru/hockey/tournaments/khl/",
        ("odds_comparison", "markets", "schedule"),
        "public_web", 4,
        notes="Odds comparison page; displayed prices must be timestamped and rechecked at the bookmaker.",
    ),
    Source(
        "Liveresult",
        "https://www.liveresult.ru/hockey/Kontinental-Hockey-League",
        ("odds_comparison", "live_scores", "results", "match_events"),
        "public_web", 4,
        notes="Use prematch odds only; never treat an in-play quote as prematch.",
    ),
    Source(
        "Leon",
        "https://leon.ru/bets/hockey",
        ("bookmaker_odds", "markets"),
        "bookmaker_web", 4,
        notes="Bookmaker's own line; verify market, outcome, and quote timestamp.",
    ),
    Source(
        "NetBet",
        "https://sport.netbet.com/ice-hockey/russia-khl/",
        ("bookmaker_odds", "markets", "results", "standings"),
        "bookmaker_web", 5,
        notes="KHL line page is publicly visible in search results; regional access and legal availability vary. Do not assume it is a Russian-licensed bookmaker.",
    ),
    Source(
        "Club official websites and social channels",
        "https://www.khl.ru/clubs/",
        ("injuries", "illness", "suspensions", "returns", "confirmed_lineups", "goalies", "press_conferences"),
        "club_publication", 1,
        notes="Highest-priority source for availability and lineup news; retain source URL and publication timestamp.",
    ),
)


def list_sources() -> list[dict]:
    """Return the catalog without implying that catalogued sources are connected."""
    return [
        {
            "name": item.name,
            "url": item.url,
            "data_types": list(item.data_types),
            "access": item.access,
            "priority": item.priority,
            "adapter_status": item.adapter_status,
            "notes": item.notes,
        }
        for item in SOURCES
    ]
