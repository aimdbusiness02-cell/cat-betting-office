import datetime as dt
import os

import pytest

from office.core.config import limits, load_env
from office.sports.nba import oa_parse

UTC = dt.timezone.utc
EV = {"id": "e1", "commence_time": "2026-12-26T01:00:00Z", "home_team": "Minnesota Timberwolves",
      "away_team": "Oklahoma City Thunder"}


def odds_body():
    e = dict(EV)
    e["bookmakers"] = [
        {"key": "fanduel", "last_update": "2026-12-24T07:33:50Z", "markets": [
            {"key": "h2h", "outcomes": [{"name": "Minnesota Timberwolves", "price": 2.56},
                                        {"name": "Oklahoma City Thunder", "price": 1.54}]},
            {"key": "spreads", "outcomes": [{"name": "Minnesota Timberwolves", "price": 1.88, "point": 4.5},
                                            {"name": "Oklahoma City Thunder", "price": 1.94, "point": -4.5}]},
            {"key": "totals", "outcomes": [{"name": "Over", "price": 1.91, "point": 214.5},
                                           {"name": "Under", "price": 1.91, "point": 214.5}]}]}]
    return [e]


def test_parse_odds_maps_sides_and_points():
    events, lines, skipped = oa_parse.parse_odds(odds_body())
    assert len(events) == 1 and skipped == 0 and len(lines) == 6
    get = lambda m, s: next(x for x in lines if x["market"] == m and x["side"] == s)
    assert get("moneyline", "home")["price_decimal"] == 2.56 and get("moneyline", "home")["point"] is None
    assert get("spread", "home")["point"] == 4.5          # handicap added to the HOME side's margin
    assert get("spread", "away")["point"] == -4.5
    assert get("total", "over")["point"] == 214.5 and get("total", "under")["price_decimal"] == 1.91
    assert get("moneyline", "away")["book_last_update"] == dt.datetime(2026, 12, 24, 7, 33, 50, tzinfo=UTC)


def test_parse_odds_skips_bad_rows_and_counts_them():
    b = odds_body()
    mk = b[0]["bookmakers"][0]["markets"]
    mk[0]["outcomes"][0]["price"] = 1.0                    # not a valid decimal price
    mk[1]["outcomes"][0].pop("point")                      # spread without a point
    mk.append({"key": "player_points", "outcomes": [{"name": "x", "price": 2.0}]})   # market we do not use
    mk[2]["outcomes"][0]["name"] = "Mystery"               # unknown outcome name
    events, lines, skipped = oa_parse.parse_odds(b)
    assert skipped == 4 and len(lines) == 3              # moneyline away, spread away, total under
    assert not any(x["market"] == "moneyline" and x["side"] == "home" for x in lines)


def test_parse_events_and_game_ref_uses_eastern_date():
    ev = oa_parse.parse_events([EV, {"id": "x"}])
    assert len(ev) == 1
    # 01:00 UTC on Dec 26 is the evening of Dec 25 in New York
    assert oa_parse.game_ref(ev[0]["home_team"], ev[0]["away_team"], ev[0]["commence_time"]) == \
        "2026-12-25|Minnesota Timberwolves|Oklahoma City Thunder"


def test_parse_scores_only_completed_and_valid():
    done = dict(EV, completed=True, scores=[{"name": "Minnesota Timberwolves", "score": "101"},
                                            {"name": "Oklahoma City Thunder", "score": "110"}])
    live = dict(EV, id="e2", completed=False, scores=[{"name": "Minnesota Timberwolves", "score": "50"},
                                                     {"name": "Oklahoma City Thunder", "score": "40"}])
    tie = dict(done, id="e3", scores=[{"name": "Minnesota Timberwolves", "score": "100"},
                                      {"name": "Oklahoma City Thunder", "score": "100"}])
    bad = dict(done, id="e4", scores=[{"name": "Someone Else", "score": "1"}, {"name": "x", "score": "2"}])
    out = oa_parse.parse_scores([done, live, tie, bad])
    assert [o["event_id"] for o in out] == ["e1"] and out[0]["home_score"] == 101 and out[0]["away_score"] == 110


def test_limits_file_has_verified_oddsapi_costs():
    c = limits()["odds"]["the_odds_api"]
    assert c["monthly_credits"] == 500 and c["cost_per_call"] == 3 and c["scores_cost"] == 2
    assert c["our_monthly_cap"] < c["monthly_credits"]


# ---------- database part (rolled back, shadow temp tables) ----------
load_env()
needs_db = pytest.mark.skipif(not os.environ.get("SUPABASE_DB_URL"), reason="no database configured")


@pytest.fixture()
def conn():
    from office.core.db import connect
    c = connect()
    for t in ("oa_events", "oa_snapshots", "oa_lines"):
        c.execute(f"create temp table {t} (like public.{t} including all)")
    yield c
    c.rollback()
    c.close()


@needs_db
def test_store_snapshot_and_scores(conn):
    from office.sports.nba import oa_store
    now = dt.datetime(2026, 12, 24, 8, 0, tzinfo=UTC)
    r = oa_store.save_snapshot(conn, body=odds_body(), kind="morning", markets="h2h,spreads,totals",
                               usage={"cost": "3", "remaining": "489"}, now=now)
    assert r["events"] == 1 and r["lines"] == 6 and r["skipped"] == 0
    assert conn.execute("select count(*) from oa_lines").fetchone()[0] == 6
    assert conn.execute("select credits_cost, n_lines from oa_snapshots").fetchone() == (3, 6)
    done = dict(EV, completed=True, scores=[{"name": "Minnesota Timberwolves", "score": "101"},
                                            {"name": "Oklahoma City Thunder", "score": "110"}])
    assert oa_store.apply_scores(conn, [done], now) == 1
    assert oa_store.apply_scores(conn, [done], now) == 0          # same scores again: nothing changes
    assert conn.execute("select completed, home_score, away_score from oa_events").fetchone() == (True, 101, 110)


def test_drop_started_never_keeps_inplay_prices():
    events, lines, _ = oa_parse.parse_odds(odds_body())
    before = dt.datetime(2026, 12, 25, 12, 0, tzinfo=UTC)          # tip is 2026-12-26 01:00Z
    after = dt.datetime(2026, 12, 26, 1, 5, tzinfo=UTC)
    e, l, dropped = oa_parse.drop_started(events, lines, before)
    assert len(e) == 1 and len(l) == 6 and dropped == 0
    e, l, dropped = oa_parse.drop_started(events, lines, after)
    assert e == [] and l == [] and dropped == 6
