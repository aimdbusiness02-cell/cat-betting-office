import datetime as dt

import pytest

from office.betting import sides

UTC = dt.timezone.utc
BOOKS = ["draftkings", "fanduel", "betmgm", "betrivers"]
SC = {"enabled": True, "agent": "bettor_sides", "model_id": "sides-v1", "shopping_books": BOOKS, "min_edge": 0.01,
      "max_edge": 0.12, "min_minutes_to_tip": 30, "max_snapshot_age_minutes": 90, "max_meeting_age_hours": 3}
TIP = dt.datetime(2099, 1, 11, 0, 30, tzinfo=UTC)
EVENT = {"event_id": "ev1", "commence_time": TIP, "home_team": "Home FC", "away_team": "Away FC"}


def ml(book, ph, pa):
    return [{"bookmaker": book, "market": "moneyline", "side": "home", "point": None, "price_decimal": ph},
            {"bookmaker": book, "market": "moneyline", "side": "away", "point": None, "price_decimal": pa}]


def meeting(pm=0.50, pf=0.53, delta=3.0):
    return {"meeting_id": 7, "p_market_home": pm, "p_final_home": pf, "delta_home_pp": delta, "summary": "Approved."}


def test_a_shift_toward_home_bets_home_at_the_best_price():
    lines = ml("fanduel", 1.95, 1.90) + ml("draftkings", 1.92, 1.92)
    b = sides.build_bet(EVENT, lines, TIP, SC, meeting())
    assert b["side"] == "home" and b["decimal_odds"] == 1.95 and b["agent"] == "bettor_sides"
    assert b["p_win"] == pytest.approx(0.53) and b["p_lo"] == pytest.approx(0.50)
    assert 1.95 * 0.53 - 1 >= SC["min_edge"] and "Meeting #7" in b["reasoning"]


def test_a_shift_toward_away_bets_away():
    lines = ml("fanduel", 1.90, 1.95) + ml("draftkings", 1.92, 1.92)
    b = sides.build_bet(EVENT, lines, TIP, SC, meeting(0.50, 0.47, -3.0))
    assert b["side"] == "away" and b["p_win"] == pytest.approx(0.53)


def test_no_bet_when_the_margin_eats_the_shift():
    lines = ml("fanduel", 1.87, 1.87) + ml("draftkings", 1.87, 1.87)           # typical vigged prices
    assert sides.build_bet(EVENT, lines, TIP, SC, meeting(0.50, 0.51, 1.0)) is None


def test_huge_edge_is_treated_as_a_stale_price():
    lines = ml("fanduel", 2.60, 1.60)
    assert sides.build_bet(EVENT, lines, TIP, SC, meeting(0.50, 0.53, 3.0)) is None


def test_missing_probability_gives_no_bet():
    assert sides.build_bet(EVENT, ml("fanduel", 2.0, 2.0), TIP, SC, meeting(0.5, None, 0.0)) is None
