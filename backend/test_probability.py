import pytest

from probability import devig_outcomes, evaluate_candidate, rank_candidates


def test_devig_removes_margin_for_complete_1x2_market():
    rows = devig_outcomes([
        {"match_id": "m1", "bookmaker": "A", "market": "regulation_1x2", "selection": "home", "price": 2.0},
        {"match_id": "m1", "bookmaker": "A", "market": "regulation_1x2", "selection": "draw", "price": 3.5},
        {"match_id": "m1", "bookmaker": "A", "market": "regulation_1x2", "selection": "away", "price": 4.0},
    ])
    assert len(rows) == 3
    assert sum(x["fair_probability"] for x in rows) == pytest.approx(1.0)
    assert all(x["overround"] > 0 for x in rows)


def test_devig_does_not_mix_books_or_incomplete_markets():
    rows = devig_outcomes([
        {"match_id": "m1", "bookmaker": "A", "market": "winner", "selection": "home", "price": 2.0},
        {"match_id": "m1", "bookmaker": "B", "market": "winner", "selection": "away", "price": 2.0},
        {"match_id": "m1", "bookmaker": "A", "market": "total", "selection": "under", "line": 4.5, "price": 1.9},
    ])
    assert rows == []


def test_khlpro_v5_price_limits_and_positive_ev():
    ok = evaluate_candidate({"odds": 2.0, "selection": "home"}, 0.60)
    assert ok["eligible"] is True
    assert ok["expected_value"] == pytest.approx(0.20)
    assert evaluate_candidate({"odds": 1.58}, 0.9)["eligible"] is False
    assert evaluate_candidate({"odds": 5.01}, 0.9)["eligible"] is False
    assert evaluate_candidate({"odds": 2.0}, 0.5)["eligible"] is False


def test_rank_candidates_never_forces_a_pick():
    rejected = evaluate_candidate({"odds": 2.0}, 0.4)
    assert rank_candidates([rejected]) == []
