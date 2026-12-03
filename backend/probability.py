"""Transparent probability and value helpers for KHLPRO v5.

Market-implied probabilities are de-vigged per bookmaker and exact market/line.
They are a consensus baseline, NOT an independent prediction model.
A pick is eligible only when an independently estimated probability is supplied.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Iterable


MIN_ODDS = 1.58
MAX_ODDS = 5.00
MODEL_VERSION = "KHLPRO-v5-value-gate"


def devig_outcomes(quotes: Iterable[dict]) -> list[dict]:
    """Normalize a complete set of mutually exclusive outcomes for one book/market."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for q in quotes:
        key = (
            q.get("match_id") or q.get("event_id"),
            q.get("bookmaker"),
            str(q.get("market", "")).strip().lower(),
            q.get("line"),
        )
        price = float(q.get("price", q.get("odds", 0)))
        if price > 1:
            groups[key].append({**q, "_price": price})

    output = []
    for key, rows in groups.items():
        # Duplicate outcomes make the implied distribution ambiguous.
        selections = [str(x.get("selection", "")).strip().lower() for x in rows]
        if len(selections) < 2 or not all(selections) or len(set(selections)) != len(selections):
            continue
        implied = [1.0 / x["_price"] for x in rows]
        overround = sum(implied)
        if overround <= 0:
            continue
        for row, raw_probability in zip(rows, implied):
            item = {k: v for k, v in row.items() if k != "_price"}
            item.update({
                "implied_probability": raw_probability,
                "fair_probability": raw_probability / overround,
                "overround": overround - 1.0,
                "fair_odds": 1.0 / (raw_probability / overround),
            })
            output.append(item)
    return output


def evaluate_candidate(candidate: dict, model_probability: float) -> dict:
    """Apply KHLPRO v5 price and positive-EV gates to one independently modelled pick."""
    odds = float(candidate["odds"])
    p = float(model_probability)
    if not 0 < p < 1:
        raise ValueError("model_probability must be strictly between 0 and 1")
    ev = p * odds - 1.0
    eligible = MIN_ODDS < odds <= MAX_ODDS and ev > 0
    return {
        **candidate,
        "model_probability": p,
        "expected_value": ev,
        "eligible": eligible,
        "rejection_reason": None if eligible else (
            "odds_outside_khlpro_v5_range" if not MIN_ODDS < odds <= MAX_ODDS
            else "non_positive_expected_value"
        ),
        "model_version": MODEL_VERSION,
    }


def rank_candidates(candidates: Iterable[dict]) -> list[dict]:
    """Rank only eligible picks; return empty list when no bet qualifies."""
    eligible = [x for x in candidates if x.get("eligible") is True]
    return sorted(eligible, key=lambda x: (x["expected_value"], x["model_probability"]), reverse=True)
