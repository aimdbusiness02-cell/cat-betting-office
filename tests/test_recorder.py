"""Recorder tests against the real database, inside a transaction that is always rolled back."""
import datetime as dt
import os

import pytest

from office.core.config import load_env

load_env()
pytestmark = pytest.mark.skipif(not os.environ.get("SUPABASE_DB_URL"), reason="no database configured")

from office.betting import kelly, recorder as rec  # noqa: E402

UTC = dt.timezone.utc
R = kelly.Rules(0.25, 0.02, 0.05, 10.0)
NOW = dt.datetime(2099, 1, 10, 20, 0, tzinfo=UTC)
TIP = dt.datetime(2099, 1, 11, 0, 30, tzinfo=UTC)


@pytest.fixture()
def conn():
    """Temp tables named like the real ones shadow them for this connection only, so the real bets and ledger are
    never touched, whatever they hold. Nothing is ever committed."""
    from office.core.db import connect
    c = connect()
    c.execute("create temp table bets (like public.bets including all)")
    c.execute("create temp table bankroll_ledger (like public.bankroll_ledger including all)")
    yield c
    c.rollback()
    c.close()


def _bet(**kw):
    b = dict(game_date=dt.date(2099, 1, 10), home_team="Home FC", away_team="Away FC", tip_time=TIP, market="moneyline",
             side="home", line=None, decimal_odds=2.0, p_win=0.6, p_lose=0.4, model_id="test", agent="tester")
    b.update(kw)
    return b


def test_full_life_of_a_bet(conn):
    rec.ensure_started(conn, 10000.0, NOW)
    r = rec.place_bet(conn, now=NOW, bet=_bet(), rules=R)
    assert r["placed"] and r["stake"] == 200.0               # 2% cap of 10,000
    assert rec.place_bet(conn, now=NOW, bet=_bet(), rules=R)["reason"] == "duplicate bet"
    ref = "2099-01-10|Home FC|Away FC"
    assert rec.record_close(conn, game_ref=ref, market="moneyline", close_line=None,
                            close_odds={"home": 1.8, "away": 2.1}, snapshot_at=NOW) == 1
    clv = conn.execute("select clv from bets where bet_id=%s", (r["bet_id"],)).fetchone()[0]
    assert float(clv) == pytest.approx(2.0 * (1 / 1.8) / (1 / 1.8 + 1 / 2.1) - 1)   # took 2.0, side closed at 1.8
    assert rec.grade_game(conn, game_ref=ref, home_score=110, away_score=100, final=True, now=NOW) == 1
    assert rec.grade_game(conn, game_ref=ref, home_score=110, away_score=100, final=True, now=NOW) == 0   # never twice
    assert rec.bankroll(conn) == pytest.approx(10200.0)
    s = rec.summary(conn)
    assert s["graded"] == 1 and s["wins"] == 1 and s["profit"] == pytest.approx(200.0)


def test_cannot_bet_after_tip_or_grade_unfinished(conn):
    rec.ensure_started(conn, 10000.0, NOW)
    late = dt.datetime(2099, 1, 11, 1, 0, tzinfo=UTC)
    assert rec.place_bet(conn, now=late, bet=_bet(), rules=R)["reason"] == "game already started"
    assert rec.place_bet(conn, now=NOW, bet=_bet(), rules=R)["placed"]
    with pytest.raises(ValueError):
        rec.grade_game(conn, game_ref="2099-01-10|Home FC|Away FC", home_score=50, away_score=40, final=False, now=NOW)


def test_daily_cap_across_bets(conn):
    rec.ensure_started(conn, 10000.0, NOW)
    got = [rec.place_bet(conn, now=NOW, bet=_bet(agent=f"a{i}"), rules=R) for i in range(4)]
    stakes = [g["stake"] for g in got]
    assert stakes == [200.0, 200.0, 100.0, 0.0]               # 500 per day in total
    assert got[3]["reason"] == "daily exposure cap reached"


def test_spread_needs_a_line_and_push_is_neutral(conn):
    rec.ensure_started(conn, 10000.0, NOW)
    with pytest.raises(ValueError):
        rec.place_bet(conn, now=NOW, bet=_bet(market="spread"), rules=R)
    r = rec.place_bet(conn, now=NOW, bet=_bet(market="spread", line=-3.0, decimal_odds=1.91, p_win=0.55, p_lose=0.40), rules=R)
    assert r["placed"]
    rec.grade_game(conn, game_ref="2099-01-10|Home FC|Away FC", home_score=103, away_score=100, final=True, now=NOW)
    assert rec.bankroll(conn) == pytest.approx(10000.0)       # push: nothing moves
    assert rec.summary(conn)["pushes"] == 1
