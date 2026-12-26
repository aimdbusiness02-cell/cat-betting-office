import datetime as dt
import os

import pytest

from office.betting import shopper as sh
from office.core.config import load_env

UTC = dt.timezone.utc
BOOKS = ["draftkings", "fanduel", "betmgm", "betrivers"]
SC = {"enabled": True, "agent": "bettor_shopper", "model_id": "shopper-v1", "shopping_books": BOOKS, "min_edge": 0.01,
      "max_edge": 0.08, "min_minutes_to_tip": 30, "max_snapshot_age_minutes": 10}
TIP = dt.datetime(2099, 1, 11, 0, 30, tzinfo=UTC)
EVENT = {"event_id": "ev1", "commence_time": TIP, "home_team": "Home FC", "away_team": "Away FC"}


def ml(book, ph, pa):
    return [{"bookmaker": book, "market": "moneyline", "side": "home", "point": None, "price_decimal": ph},
            {"bookmaker": book, "market": "moneyline", "side": "away", "point": None, "price_decimal": pa}]


def test_best_prices_picks_the_highest_per_side():
    lines = ml("fanduel", 1.80, 2.22) + ml("draftkings", 1.85, 2.00) + ml("pinnacle", 3.0, 3.0)
    b = sh.best_prices(lines, BOOKS)
    assert b == {"home": (1.85, "draftkings"), "away": (2.22, "fanduel")}      # pinnacle is not a shopping book


def test_bets_the_side_with_the_larger_edge_at_the_best_book():
    lines = ml("fanduel", 1.80, 2.22) + ml("draftkings", 1.85, 2.00) + ml("betmgm", 1.83, 2.02)
    b = sh.build_bet(EVENT, lines, TIP, SC, BOOKS, 2)
    assert b is not None and b["agent"] == "bettor_shopper"
    assert b["side"] == "away" and b["decimal_odds"] == 2.22 and b["odds_source"] == "theoddsapi:fanduel"
    assert b["p_win"] + b["p_lose"] == pytest.approx(1.0)
    assert b["decimal_odds"] * b["p_win"] - 1.0 >= SC["min_edge"]


def test_no_bet_when_all_books_agree_or_the_gap_is_suspicious():
    same = ml("fanduel", 1.91, 1.91) + ml("draftkings", 1.91, 1.91) + ml("betmgm", 1.91, 1.91)
    assert sh.build_bet(EVENT, same, TIP, SC, BOOKS, 2) is None
    stale = same + ml("betrivers", 1.91, 2.60)                                    # a 30%+ gap: stale or wrong
    assert sh.build_bet(EVENT, stale, TIP, SC, BOOKS, 2) is None


def test_no_bet_without_a_consensus():
    assert sh.build_bet(EVENT, ml("fanduel", 1.5, 3.0), TIP, SC, BOOKS, 2) is None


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
def test_run_places_a_kelly_sized_bet_once_and_counts_as_real(conn):
    from office.betting import kelly, recorder
    rules = kelly.Rules(0.25, 0.02, 0.05, 10.0)
    now = TIP - dt.timedelta(hours=4)
    conn.execute("insert into oa_events(event_id, commence_time, home_team, away_team) values ('ev1',%s,'Home FC','Away FC')", (TIP,))
    sid = conn.execute("insert into oa_snapshots(fetched_at, kind, markets, n_events, n_lines) values (%s,'morning','x',1,6)"
                       " returning snapshot_id", (now - dt.timedelta(minutes=2),)).fetchone()[0]
    for bk, (ph, pa) in (("fanduel", (1.80, 2.22)), ("draftkings", (1.85, 2.00)), ("betmgm", (1.83, 2.02))):
        conn.execute("insert into oa_lines values (%s,'ev1',%s,'moneyline','home',null,%s,%s)", (sid, bk, ph, now))
        conn.execute("insert into oa_lines values (%s,'ev1',%s,'moneyline','away',null,%s,%s)", (sid, bk, pa, now))
    settle = {"consensus_books": BOOKS, "min_books": 2}
    assert sh.run(conn, now, SC, settle, rules, 10000.0)["placed"] == 1
    assert sh.run(conn, now, SC, settle, rules, 10000.0)["placed"] == 0
    stake = float(conn.execute("select stake from bets").fetchone()[0])
    assert 10.0 <= stake <= 0.02 * 10000.0 + 1e-6
    conn.execute("update oa_events set completed=true, home_score=100, away_score=90")
    from office.betting import oa_settle
    assert oa_settle.grade_finished(conn, TIP + dt.timedelta(hours=3)) == 1
    assert recorder.summary(conn)["graded"] == 1                                  # real scope: it counts toward the gates


def two(book, market, a, b, pa, pb, pt_a, pt_b):
    sa, sb = ("home", "away") if market == "spread" else ("over", "under")
    return [{"bookmaker": book, "market": market, "side": sa, "point": pt_a, "price_decimal": pa},
            {"bookmaker": book, "market": market, "side": sb, "point": pt_b, "price_decimal": pb}]


def test_spread_is_shopped_only_at_the_consensus_line():
    lines = (two("fanduel", "spread", 0, 0, 1.91, 1.91, -3.5, 3.5) + two("draftkings", "spread", 0, 0, 1.91, 1.91, -3.5, 3.5)
             + two("betmgm", "spread", 0, 0, 1.91, 1.91, -3.5, 3.5)
             + two("betrivers", "spread", 0, 0, 2.30, 1.60, -4.5, 4.5))       # a better price, but on a different line
    assert sh.build_bet(EVENT, lines, TIP, SC, BOOKS, 2, "spread") is None
    lines += two("fanduel", "spread", 0, 0, 1.91, 1.91, -3.5, 3.5)[:0]
    lines = [x for x in lines if x["bookmaker"] != "fanduel"] + two("fanduel", "spread", 0, 0, 2.15, 1.75, -3.5, 3.5)
    b = sh.build_bet(EVENT, lines, TIP, SC, BOOKS, 2, "spread")
    assert b is not None and b["market"] == "spread" and b["side"] == "home" and b["line"] == -3.5
    assert b["decimal_odds"] == 2.15 and b["agent"] == "bettor_shopper"      # no per-market agents in this config


def test_total_bet_carries_the_line_and_its_own_agent():
    cfg = {**SC, "agents": {"total": "bettor_shopper_total"}}
    lines = (two("fanduel", "total", 0, 0, 2.15, 1.75, 236.5, 236.5) + two("draftkings", "total", 0, 0, 1.91, 1.91, 236.5, 236.5)
             + two("betmgm", "total", 0, 0, 1.91, 1.91, 236.5, 236.5))
    b = sh.build_bet(EVENT, lines, TIP, cfg, BOOKS, 2, "total")
    assert b is not None and b["side"] == "over" and b["line"] == 236.5 and b["agent"] == "bettor_shopper_total"
