import datetime as dt
import os

import pytest

from office.betting import kelly, risk
from office.core.config import load_env

CFG = {"enabled": True, "halt_below_fraction": 0.80, "max_game_fraction": 0.03, "max_open_fraction": 0.10}
ST = {"bankroll": 10000.0, "start_bankroll": 10000.0, "game_open": 0.0, "open_total": 0.0, "opposite_open": False}
UTC = dt.timezone.utc
TIP = dt.datetime(2099, 1, 11, 0, 30, tzinfo=UTC)


def test_ok_returns_the_room_left_on_the_game():
    v = risk.check({}, {**ST, "game_open": 100.0}, CFG, 10.0)
    assert v["ok"] and v["max_stake"] == pytest.approx(200.0)               # 3% of 10,000 minus 100 already open


def test_total_open_cap_can_be_the_binding_one():
    v = risk.check({}, {**ST, "open_total": 950.0}, CFG, 10.0)
    assert v["ok"] and v["max_stake"] == pytest.approx(50.0)                # 10% of 10,000 minus 950


def test_no_room_is_a_veto():
    assert not risk.check({}, {**ST, "game_open": 295.0}, CFG, 10.0)["ok"]
    assert "exposure" in risk.check({}, {**ST, "open_total": 1000.0}, CFG, 10.0)["reason"]


def test_kill_switch_and_opposite_side():
    v = risk.check({}, {**ST, "bankroll": 7999.0}, CFG, 10.0)
    assert not v["ok"] and "kill switch" in v["reason"]
    assert not risk.check({}, {**ST, "opposite_open": True}, CFG, 10.0)["ok"]
    assert risk.check({}, {**ST, "bankroll": 8000.0}, CFG, 10.0)["ok"]      # exactly 80% is allowed


load_env()
needs_db = pytest.mark.skipif(not os.environ.get("SUPABASE_DB_URL"), reason="no database configured")


@pytest.fixture()
def conn():
    from office.core.db import connect
    c = connect()
    for t in ("bets", "bankroll_ledger"):
        c.execute(f"create temp table {t} (like public.{t} including all)")
    yield c
    c.rollback()
    c.close()


def bet(agent="bettor_shopper", side="home", market="moneyline", line=None, away="Away FC"):
    return {"game_date": dt.date(2099, 1, 10), "home_team": "Home FC", "away_team": away, "tip_time": TIP, "market": market,
            "side": side, "line": line, "decimal_odds": 2.2, "p_win": 0.52, "p_lose": 0.48, "model_id": "t", "agent": agent}


@needs_db
def test_place_with_risk_caps_the_stake_and_blocks_the_other_side(conn):
    from office.betting import recorder
    rules = kelly.Rules(0.25, 0.02, 0.05, 10.0)
    now = TIP - dt.timedelta(hours=5)
    recorder.ensure_started(conn, 10000.0, now)
    cfg = {**CFG, "max_game_fraction": 0.0015}                              # 15 pesos of room on one game
    r = risk.place_with_risk(conn, now=now, bet=bet(), rules=rules, cfg=cfg)
    assert r["placed"] and r["stake"] <= 15.0 + 1e-9
    r2 = risk.place_with_risk(conn, now=now, bet=bet(agent="bettor_sides", side="away"), rules=rules, cfg=CFG)
    assert not r2["placed"] and r2["reason"].startswith("risk:")
    r3 = risk.place_with_risk(conn, now=now, bet=bet(agent="bettor_x", market="spread", line=-3.5), rules=rules, cfg=cfg)
    assert not r3["placed"]                                                 # game cap already used up
    assert risk.place_with_risk(conn, now=now, bet=bet(agent="bettor_y"), rules=rules, cfg=None)["placed"]   # no layer: Kelly only
