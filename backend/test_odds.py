from datetime import datetime, timedelta, timezone
import pytest

from odds import OddsQuote, best_quotes, calculate_ev


def quote(book, price, *, market="moneyline", selection="home", line=None, age=20):
    return OddsQuote(
        event_id="match-1", home="Team A", away="Team B",
        market=market, selection=selection, line=line, odds=price,
        bookmaker=book, source="test-feed",
        captured_at=datetime.now(timezone.utc) - timedelta(seconds=age),
    )


def test_best_quote_compares_only_same_market_and_selection():
    rows = best_quotes([
        quote("Book A", 1.90),
        quote("Book B", 2.05),
        quote("Book C", 2.20, selection="away"),
        quote("Book D", 2.30, market="total", selection="under", line=4.5),
    ])
    home = next(x for x in rows if x["market"] == "moneyline" and x["selection"] == "home")
    assert home["odds"] == 2.05
    assert home["bookmaker"] == "Book B"
    assert len(rows) == 3


def test_stale_quotes_are_discarded():
    rows = best_quotes([quote("Old Book", 3.0, age=600)], max_age_seconds=300)
    assert rows == []


def test_line_is_part_of_market_identity():
    rows = best_quotes([
        quote("A", 1.90, market="total", selection="under", line=4.5),
        quote("B", 2.00, market="total", selection="under", line=5.5),
    ])
    assert len(rows) == 2


def test_expected_value():
    assert calculate_ev(0.60, 2.0) == pytest.approx(0.20)


def test_invalid_probability_rejected():
    with pytest.raises(ValueError):
        calculate_ev(1.0, 2.0)
