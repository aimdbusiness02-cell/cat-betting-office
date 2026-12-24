import datetime as dt
import os

import pytest

from office.betting import oa_close
from office.core.config import load_env

BOOKS = ["draftkings", "fanduel", "betmgm", "betrivers"]


def ln(book, market, side, price, point=None):
    return {"bookmaker": book, "market": market, "side": side, "point": point, "price_decimal": price}


def pair(book, market, pa, pb, point_a=None, point_b=None):
    a, b = ("home", "away") if market != "total" else ("over", "under")
    return [ln(book, market, a, pa, point_a), ln(book, market, b, pb, point_b)]


def test_moneyline_consensus_averages_devigged_books():
    lines = pair("draftkings", "moneyline", 1.9, 1.9) + pair("fanduel", "moneyline", 1.8, 2.1)
    r = oa_close.reference(lines, "moneyline", BOOKS)
    assert r["n_books"] == 2 and r["line"] == {"home": None, "away": None}
    p_fd = (1 / 1.8) / (1 / 1.8 + 1 / 2.1)
    assert r["p"]["home"] == pytest.approx((0.5 + p_fd) / 2) and r["p"]["home"] + r["p"]["away"] == pytest.approx(1.0)


def test_books_outside_the_list_and_one_sided_books_are_ignored():
    lines = (pair("draftkings", "moneyline", 1.9, 1.9) + pair("lowvig", "moneyline", 1.5, 2.8)
             + [ln("fanduel", "moneyline", "home", 1.8)])               # fanduel quotes only one side
    assert oa_close.reference(lines, "moneyline", BOOKS, min_books=2) is None
    assert oa_close.reference(lines, "moneyline", BOOKS, min_books=1)["n_books"] == 1


def test_spread_uses_the_most_common_line_and_flags_both_sides():
    lines = (pair("draftkings", "spread", 1.91, 1.91, -3.5, 3.5) + pair("fanduel", "spread", 1.95, 1.87, -3.5, 3.5)
             + pair("betmgm", "spread", 1.91, 1.91, -4.5, 4.5))
    r = oa_close.reference(lines, "spread", BOOKS)
    assert r["line"] == {"home": -3.5, "away": 3.5} and r["n_books"] == 2


def test_spread_with_inconsistent_points_is_skipped():
    lines = pair("draftkings", "spread", 1.91, 1.91, -3.5, 4.5)            # not mirror images
    assert oa_close.reference(lines, "spread", BOOKS, min_books=1) is None


def test_total_requires_same_point_on_both_sides():
    ok = pair("draftkings", "total", 1.9, 1.9, 220.5, 220.5) + pair("fanduel", "total", 1.9, 1.9, 220.5, 220.5)
    r = oa_close.reference(ok, "total", BOOKS)
    assert r["line"] == {"over": 220.5, "under": 220.5} and r["p"]["over"] == pytest.approx(0.5)
    bad = pair("draftkings", "total", 1.9, 1.9, 220.5, 221.5)
    assert oa_close.reference(bad, "total", BOOKS, min_books=1) is None


def test_ties_between_lines_pick_the_smaller_absolute_line():
    lines = (pair("draftkings", "spread", 1.91, 1.91, -4.5, 4.5) + pair("fanduel", "spread", 1.91, 1.91, -3.5, 3.5))
    assert oa_close.reference(lines, "spread", BOOKS, min_books=1)["line"]["home"] == -3.5


# ---------------- database part: closing values and grading end to end (rolled back) ----------------
load_env()
UTC = dt.timezone.utc
needs_db = pytest.mark.skipif(not os.environ.get("SUPABASE_DB_URL"), reason="no database configured")


@pytest.fixture()
def conn():
    from office.core.db import connect
    c = connect()
    for t in ("bets", "bankroll_ledger", "oa_events", "oa_snapshots", "oa_lines"):
        c.execute(f"create temp table {t} (like public.{t} including all)")
    yield c
    c.rollback()
    c.close()


CFG = {"consensus_books": BOOKS, "min_books": 2, "max_close_age_minutes": 15}
TIP = dt.datetime(2099, 1, 11, 0, 30, tzinfo=UTC)
NOW = dt.datetime(2099, 1, 10, 20, 0, tzinfo=UTC)


def _setup(conn, close_minutes_before_tip=5, home_line=-3.5):
    from office.betting import kelly, recorder
    conn.execute("insert into oa_events(event_id, commence_time, home_team, away_team) values ('ev1',%s,'Home FC','Away FC')", (TIP,))
    recorder.ensure_started(conn, 10000.0, NOW)
    rules = kelly.Rules(0.25, 0.02, 0.05, 10.0)
    base = dict(game_date=dt.date(2099, 1, 10), home_team="Home FC", away_team="Away FC", tip_time=TIP, p_win=0.6,
                p_lose=0.4, model_id="t", event_id="ev1")
    ml = recorder.place_bet(conn, now=NOW, rules=rules, bet=dict(base, market="moneyline", side="home", line=None,
                            decimal_odds=2.1, agent="a1"))
    sp = recorder.place_bet(conn, now=NOW, rules=rules, bet=dict(base, market="spread", side="away", line=-home_line,
                            decimal_odds=1.95, agent="a2"))
    at = TIP - dt.timedelta(minutes=close_minutes_before_tip)
    sid = conn.execute("insert into oa_snapshots(fetched_at, kind, markets, n_events, n_lines) values (%s,'closing','x',1,8)"
                       " returning snapshot_id", (at,)).fetchone()[0]
    rows = []
    for bk in ("draftkings", "fanduel"):
        rows += [(sid, "ev1", bk, "moneyline", "home", None, 1.8, at), (sid, "ev1", bk, "moneyline", "away", None, 2.1, at),
                 (sid, "ev1", bk, "spread", "home", -3.5, 1.91, at), (sid, "ev1", bk, "spread", "away", 3.5, 1.91, at)]
    for r in rows:
        conn.execute("insert into oa_lines values (%s,%s,%s,%s,%s,%s,%s,%s)", r)
    return ml["bet_id"], sp["bet_id"]


@needs_db
def test_closing_values_then_grading(conn):
    from office.betting import oa_settle, recorder
    ml, sp = _setup(conn)
    assert oa_settle.record_closes(conn, NOW, CFG)["closed"] == 0                 # game has not started yet
    after = TIP + dt.timedelta(minutes=1)
    r = oa_settle.record_closes(conn, after, CFG)
    assert r["closed"] == 2
    p_home = (1 / 1.8) / (1 / 1.8 + 1 / 2.1)
    clv_ml = float(conn.execute("select clv from bets where bet_id=%s", (ml,)).fetchone()[0])
    assert clv_ml == pytest.approx(2.1 * p_home - 1)
    clv_sp = float(conn.execute("select clv from bets where bet_id=%s", (sp,)).fetchone()[0])
    assert clv_sp == pytest.approx(1.95 * 0.5 - 1)                                # away +3.5, same line at close
    assert oa_settle.grade_finished(conn, after) == 0                             # not completed yet
    conn.execute("update oa_events set completed=true, home_score=110, away_score=100 where event_id='ev1'")
    assert oa_settle.grade_finished(conn, after) == 2
    assert oa_settle.grade_finished(conn, after) == 0
    s = recorder.summary(conn)
    assert s["graded"] == 2 and s["wins"] == 1 and s["losses"] == 1               # home wins ML; away +3.5 loses by 10


@needs_db
def test_stale_snapshot_gives_no_clv_and_records_why(conn):
    from office.betting import oa_settle
    ml, sp = _setup(conn, close_minutes_before_tip=40)                            # 40 min old at tip: not a close
    r = oa_settle.record_closes(conn, TIP + dt.timedelta(minutes=1), CFG)
    assert r["no_snapshot"] == 1 and r["closed"] == 0
    row = conn.execute("select clv, clv_note from bets where bet_id=%s", (ml,)).fetchone()
    assert row[0] is None and "no snapshot" in row[1]
    assert oa_settle.record_closes(conn, TIP + dt.timedelta(minutes=2), CFG)["no_snapshot"] == 0   # not retried forever


@needs_db
def test_line_move_means_no_clv_for_the_spread_bet(conn):
    from office.betting import oa_settle
    ml, sp = _setup(conn, home_line=-2.5)                                          # bet at away +2.5, closed at +3.5
    oa_settle.record_closes(conn, TIP + dt.timedelta(minutes=1), CFG)
    row = conn.execute("select clv, clv_note from bets where bet_id=%s", (sp,)).fetchone()
    assert row[0] is None and "line moved" in row[1]
