import datetime as dt
import os

import pytest

from office.betting import control_bets as cb
from office.core.config import load_env

UTC = dt.timezone.utc
CC = {"enabled": True, "agent": "control_coin", "model_id": "control-v1", "book": "fanduel", "flat_stake": 10,
      "min_minutes_to_tip": 30, "max_snapshot_age_minutes": 10}
BOOKS = ["draftkings", "fanduel", "betmgm", "betrivers"]
TIP = dt.datetime(2099, 1, 11, 0, 30, tzinfo=UTC)
EVENT = {"event_id": "ev1", "commence_time": TIP, "home_team": "Home FC", "away_team": "Away FC"}


def ml(book, ph, pa):
    return [{"bookmaker": book, "market": "moneyline", "side": "home", "point": None, "price_decimal": ph},
            {"bookmaker": book, "market": "moneyline", "side": "away", "point": None, "price_decimal": pa}]


def test_pick_side_is_reproducible_and_balanced():
    assert cb.pick_side("abc") == cb.pick_side("abc")
    sides = [cb.pick_side(f"event{i}") for i in range(2000)]
    assert 0.45 < sides.count("home") / 2000 < 0.55


def test_build_bet_uses_one_books_price_and_consensus_probability():
    lines = ml("fanduel", 1.8, 2.1) + ml("draftkings", 1.9, 1.95)
    b = cb.build_bet(EVENT, lines, TIP, CC, BOOKS, 2)
    side = cb.pick_side("ev1")
    assert b["agent"] == "control_coin" and b["side"] == side and b["market"] == "moneyline"
    assert b["decimal_odds"] == (1.8 if side == "home" else 2.1)             # the fanduel price, not the best price
    assert b["p_win"] + b["p_lose"] == pytest.approx(1.0)
    assert b["game_date"] == dt.date(2099, 1, 10)                             # 00:30Z is the evening of the 10th in New York


def test_build_bet_none_without_the_book_or_consensus():
    assert cb.build_bet(EVENT, ml("draftkings", 1.9, 1.9) + ml("betmgm", 1.9, 1.9), TIP, CC, BOOKS, 2) is None   # no fanduel
    assert cb.build_bet(EVENT, ml("fanduel", 1.9, 1.9), TIP, CC, BOOKS, 2) is None                              # 1 book only


load_env()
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


@needs_db
def test_flat_stake_only_for_control_agents(conn):
    from office.betting import kelly, recorder
    rules = kelly.Rules(0.25, 0.02, 0.05, 10.0)
    now = TIP - dt.timedelta(hours=4)
    recorder.ensure_started(conn, 10000.0, now)
    bet = dict(game_date=dt.date(2099, 1, 10), home_team="H", away_team="A", tip_time=TIP, market="moneyline", side="home",
               line=None, decimal_odds=1.9, p_win=0.5, p_lose=0.5, model_id="t", agent="someone_real")
    with pytest.raises(ValueError):
        recorder.place_bet(conn, now=now, bet=bet, rules=rules, flat_stake=10.0)
    r = recorder.place_bet(conn, now=now, bet=dict(bet, agent="control_x"), rules=rules, flat_stake=10.0)
    assert r["placed"] and r["stake"] == 10.0


@needs_db
def test_control_run_places_once_and_is_kept_out_of_the_real_summary(conn):
    from office.betting import kelly, recorder
    rules = kelly.Rules(0.25, 0.02, 0.05, 10.0)
    now = TIP - dt.timedelta(hours=4)
    conn.execute("insert into oa_events(event_id, commence_time, home_team, away_team) values ('ev1',%s,'Home FC','Away FC')", (TIP,))
    sid = conn.execute("insert into oa_snapshots(fetched_at, kind, markets, n_events, n_lines) values (%s,'morning','x',1,4)"
                       " returning snapshot_id", (now - dt.timedelta(minutes=2),)).fetchone()[0]
    for bk, (ph, pa) in (("fanduel", (1.8, 2.1)), ("draftkings", (1.85, 2.0))):
        conn.execute("insert into oa_lines values (%s,'ev1',%s,'moneyline','home',null,%s,%s)", (sid, bk, ph, now))
        conn.execute("insert into oa_lines values (%s,'ev1',%s,'moneyline','away',null,%s,%s)", (sid, bk, pa, now))
    settle = {"consensus_books": BOOKS, "min_books": 2}
    assert cb.run(conn, now, CC, settle, rules, 10000.0)["placed"] == 1
    assert cb.run(conn, now, CC, settle, rules, 10000.0)["placed"] == 0           # same event: never twice
    assert cb.run(conn, now + dt.timedelta(minutes=30), CC, settle, rules, 10000.0)["skipped"] == "no fresh snapshot"
    conn.execute("update oa_events set completed=true, home_score=100, away_score=90")
    from office.betting import oa_settle
    assert oa_settle.grade_finished(conn, TIP + dt.timedelta(hours=3)) == 1
    assert recorder.summary(conn)["graded"] == 0                                  # real scope excludes control bets
    assert recorder.summary(conn, scope="control")["graded"] == 1
    assert recorder.summary(conn, scope="all")["graded"] == 1
