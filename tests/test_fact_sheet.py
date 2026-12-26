import datetime as dt
import os

import pytest
import yaml

from office.core.config import ROOT, load_env
from office.research import fact_sheet as fs

UTC = dt.timezone.utc
CFG = yaml.safe_load((ROOT / "config" / "factsheet.yaml").read_text(encoding="utf-8"))
BOOKS = ["draftkings", "fanduel", "betmgm", "betrivers"]
TIP = dt.datetime(2099, 1, 11, 0, 30, tzinfo=UTC)                       # 19:30 ET on Jan 10
EVENT = {"event_id": "ev1", "home_team": "Home FC", "away_team": "Away FC", "commence_time": TIP}


def book_lines(book, ml, sp, tot):
    """ml=(home, away) prices; sp=(home_line, home_price, away_price); tot=(line, over, under)."""
    out = [{"bookmaker": book, "market": "moneyline", "side": "home", "point": None, "price_decimal": ml[0]},
           {"bookmaker": book, "market": "moneyline", "side": "away", "point": None, "price_decimal": ml[1]}]
    if sp:
        out += [{"bookmaker": book, "market": "spread", "side": "home", "point": sp[0], "price_decimal": sp[1]},
                {"bookmaker": book, "market": "spread", "side": "away", "point": -sp[0], "price_decimal": sp[2]}]
    if tot:
        out += [{"bookmaker": book, "market": "total", "side": "over", "point": tot[0], "price_decimal": tot[1]},
                {"bookmaker": book, "market": "total", "side": "under", "point": tot[0], "price_decimal": tot[2]}]
    return out


def slate(ml, sp_line, tot_line):
    lines = []
    for b in BOOKS:
        lines += book_lines(b, ml, (sp_line, 1.91, 1.91), (tot_line, 1.91, 1.91))
    return lines


def snap(i, kind, minutes_before_tip):
    return {"snapshot_id": i, "kind": kind, "fetched_at": TIP - dt.timedelta(minutes=minutes_before_tip)}


def make(cur_lines, base_lines=None, **kw):
    base = None
    if base_lines is not None:
        s = snap(1, "morning", 600)
        base = {**s, "lines": base_lines}
    return fs.build(event=EVENT, lines=cur_lines, snapshot=kw.get("snapshot", snap(2, "closing", 10)), baseline=base,
                    hoops=kw.get("hoops"), prev_tips=kw.get("prev", {}), cfg=CFG, consensus_books=BOOKS, min_books=2)


def test_market_block_values():
    m = make(slate((1.80, 2.10), -3.5, 224.5))["market"]
    assert 0.5 < m["moneyline"]["p_home"] < 0.6 and abs(m["moneyline"]["p_home"] + m["moneyline"]["p_away"] - 1) < 1e-3
    assert m["spread"]["home_line"] == -3.5 and m["total"]["line"] == 224.5
    assert m["derived"]["margin_home"] == 3.5                                   # home favoured by 3.5
    assert m["derived"]["implied_home_points"] == pytest.approx(114.0) and m["derived"]["implied_away_points"] == pytest.approx(110.5)
    assert m["moneyline"]["best_home_price"] == 1.8 and set(m["books_moneyline"]) == set(BOOKS)


def test_no_baseline_means_unknown_movement():
    s = make(slate((1.80, 2.10), -3.5, 224.5))
    assert s["movement"]["flag"] == "unknown" and s["movement"]["available"] is False
    assert any("movement unknown" in q for q in s["data_quality"])


def test_movement_levels_and_direction():
    base = slate((1.80, 2.10), -3.5, 224.5)
    same = make(slate((1.80, 2.10), -3.5, 224.5), base)
    assert same["movement"]["flag"] == "none" and same["movement"]["toward"] is None
    small = make(slate((1.80, 2.10), -3.0, 224.5), base)["movement"]           # margin 3.5 -> 3.0: 0.5 pt toward away
    assert small["flag"] == "small" and small["toward"] == "away" and small["margin_home_change"] == -0.5
    big = make(slate((2.00, 1.90), -2.0, 227.5), base)["movement"]             # big move toward the away team, total +3
    assert big["flag"] == "big" and big["toward"] == "away" and big["total_change"] == 3.0
    assert big["p_home_change_pp"] < -4 and "big" in big["reason"]


def test_rest_days_use_eastern_dates_and_flag_back_to_back():
    prev_b2b = dt.datetime(2099, 1, 10, 0, 0, tzinfo=UTC)                      # 19:00 ET on Jan 9: yesterday in ET
    prev_rested = dt.datetime(2099, 1, 7, 1, 0, tzinfo=UTC)                    # Jan 6 ET: 3 days off
    sc = fs.schedule_block(TIP, prev_b2b, prev_rested, "2026-12-24")
    assert sc["home_rest_days"] == 0 and sc["home_back_to_back"] is True
    assert sc["away_rest_days"] == 3 and sc["rest_edge_home"] == -3
    unknown = fs.schedule_block(TIP, None, prev_b2b, "2026-12-24")
    assert "home_rest_days" not in unknown and "rest_edge_home" not in unknown      # unknown is not "rested"


def test_second_feed_pinnacle_difference():
    h = book_lines("pinnacle", (1.75, 2.20), None, None) + book_lines("fanduel", (1.8, 2.1), None, None)
    s = make(slate((1.80, 2.10), -3.5, 224.5), hoops={"lines": h, "start_time": TIP + dt.timedelta(minutes=10)})["second_feed"]
    assert s["books"] == 2 and s["actual_start_utc"].endswith("00:40Z") and "pinnacle_minus_consensus_pp" in s
    assert make(slate((1.80, 2.10), -3.5, 224.5))["second_feed"] == {}


def test_flatten_is_citable_and_hash_is_stable():
    s = make(slate((1.80, 2.10), -3.5, 224.5), slate((1.80, 2.10), -3.5, 224.5), prev={"home": TIP - dt.timedelta(days=2)})
    flat = fs.flatten(s)
    assert "market.moneyline.p_home" in flat and "movement.flag" in flat and "schedule.home_rest_days" in flat
    assert "blind_spots" not in flat and all(not isinstance(v, (list, dict)) for v in flat.values())
    assert fs.sheet_hash(s) == fs.sheet_hash(dict(reversed(list(s.items()))))
    assert "BLIND" not in fs.render(s) and "movement:" in fs.render(s)
    assert s["blind_spots"] and "injur" in s["blind_spots"][0]


def test_missing_markets_are_reported_not_invented():
    only_ml = []
    for b in BOOKS:
        only_ml += book_lines(b, (1.8, 2.1), None, None)
    s = make(only_ml)
    assert "spread" not in s["market"] and "total" not in s["market"] and "derived" not in s["market"]
    assert "no spread consensus" in s["data_quality"] and "no total consensus" in s["data_quality"]


load_env()
needs_db = pytest.mark.skipif(not os.environ.get("SUPABASE_DB_URL"), reason="no database configured")


@pytest.fixture()
def conn():
    from office.core.db import connect
    c = connect()
    for t in ("oa_events", "oa_snapshots", "oa_lines", "hp_games", "hp_snapshots", "hp_lines", "fact_sheets", "events"):
        c.execute(f"create temp table {t} (like public.{t} including all)")
    yield c
    c.rollback()
    c.close()


@needs_db
def test_build_after_snapshot_stores_one_sheet_per_game_with_movement(conn):
    from office.research import fact_store
    prev = TIP - dt.timedelta(days=1, hours=1)
    conn.execute("insert into oa_events(event_id, commence_time, home_team, away_team) values ('p','%s','Home FC','Zed FC')" % prev)
    conn.execute("insert into oa_events(event_id, commence_time, home_team, away_team) values ('ev1',%s,'Home FC','Away FC')", (TIP,))
    ids = []
    for kind, mins, ml, sp in (("morning", 600, (1.80, 2.10), -3.5), ("closing", 10, (2.00, 1.90), -2.0)):
        t = TIP - dt.timedelta(minutes=mins)
        sid = conn.execute("insert into oa_snapshots(fetched_at, kind, markets, n_events, n_lines) values (%s,%s,'x',1,1) returning snapshot_id",
                           (t, kind)).fetchone()[0]
        ids.append(sid)
        for x in slate(ml, sp, 224.5):
            conn.execute("insert into oa_lines(snapshot_id, event_id, bookmaker, market, side, point, price_decimal) values (%s,'ev1',%s,%s,%s,%s,%s)",
                         (sid, x["bookmaker"], x["market"], x["side"], x["point"], x["price_decimal"]))
    res = fact_store.build_for_snapshot(conn, ids[1], store=True)
    assert len(res) == 1 and res[0]["flag"] in ("small", "big")
    sheet = res[0]["sheet"]
    assert sheet["movement"]["from_kind"] == "morning"
    assert sheet["schedule"]["home_rest_days"] == 0 and "away_rest_days" not in sheet["schedule"]   # away team has no earlier game on file
    assert conn.execute("select count(*), min(flag) from fact_sheets").fetchone()[0] == 1
    assert fact_store.build_for_snapshot(conn, ids[1], store=True) and conn.execute("select count(*) from fact_sheets").fetchone()[0] == 1   # idempotent
    first = fact_store.build_for_snapshot(conn, ids[0], store=False)[0]["sheet"]
    assert first["movement"]["flag"] == "unknown"                                # the morning snapshot has no earlier price


@needs_db
def test_build_after_snapshot_uses_only_a_fresh_snapshot(conn):
    from office.research import fact_store
    conn.execute("insert into oa_events(event_id, commence_time, home_team, away_team) values ('ev1',%s,'Home FC','Away FC')", (TIP,))
    sid = conn.execute("insert into oa_snapshots(fetched_at, kind, markets, n_events, n_lines) values (%s,'closing','x',1,1) returning snapshot_id",
                       (TIP - dt.timedelta(minutes=10),)).fetchone()[0]
    for x in slate((1.80, 2.10), -3.5, 224.5):
        conn.execute("insert into oa_lines(snapshot_id, event_id, bookmaker, market, side, point, price_decimal) values (%s,'ev1',%s,%s,%s,%s,%s)",
                     (sid, x["bookmaker"], x["market"], x["side"], x["point"], x["price_decimal"]))
    stale = fact_store.build_after_snapshot(conn, TIP + dt.timedelta(hours=3), "closing")
    assert stale["built"] == 0
    fresh = fact_store.build_after_snapshot(conn, TIP - dt.timedelta(minutes=9), "closing")
    assert fresh["built"] == 1 and fresh["flags"]["unknown"] == 1
