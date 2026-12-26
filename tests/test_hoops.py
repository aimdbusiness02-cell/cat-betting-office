import datetime as dt
import os

import pytest

from office.core.config import load_env
from office.sports.nba import hp_parse

UTC = dt.timezone.utc
BODY = {"count": 2, "games": [
    {"game_id": 1641448432, "competition": "NBA", "home": "Golden State Warriors", "away": "Denver Nuggets",
     "start_time": "2026-12-26T03:40:00Z", "updated_at": "2026-12-26T01:34:05Z",
     "periods": {"ft": {
         "fanduel": {"moneyline": {"home": 2.6, "away": 1.526}, "spread": {"line": 4.5, "home": 1.893, "away": 1.926},
                     "total": {"line": 235.5, "over": 1.87, "under": 1.952}},
         "betway": {"moneyline": {"home": 2.5, "away": 1.526}, "spread": {"line": 4.5, "home": 1.909, "away": 1.909},
                    "team_total_away": {"line": 120.5, "over": 1.952, "under": 1.87},
                    "total": {"line": 236.5, "over": 1.9, "under": 1.9}}}}},
    {"game_id": 7, "home": "A", "away": "B", "start_time": "2026-12-25T00:00:00Z",
     "periods": {"ft": {"pinnacle": {"moneyline": {"home": 1.5, "away": 2.7}}}}},
    {"game_id": None, "home": "X", "away": "Y", "start_time": "2026-12-26T03:40:00Z"}]}


def test_parse_prices_points_and_skips():
    games, lines, skipped = hp_parse.parse_games(BODY)
    assert [g["game_id"] for g in games] == ["1641448432", "7"] and skipped == 1   # the game without an id is skipped
    fd = {(x["market"], x["side"]): x for x in lines if x["bookmaker"] == "fanduel"}
    assert fd[("moneyline", "home")]["price_decimal"] == 2.6 and fd[("moneyline", "home")]["point"] is None
    assert fd[("spread", "home")]["point"] == 4.5 and fd[("spread", "away")]["point"] == -4.5   # home handicap assumption
    assert fd[("total", "over")]["point"] == 235.5 and fd[("total", "under")]["point"] == 235.5
    assert not any(x["market"].startswith("team_total") for x in lines)                          # team totals not stored
    assert {x["point"] for x in lines if x["bookmaker"] == "betway" and x["market"] == "total"} == {236.5}


def test_bad_prices_are_skipped():
    body = {"games": [{"game_id": 1, "home": "A", "away": "B", "start_time": "2030-01-01T00:00:00Z",
                       "periods": {"ft": {"x": {"moneyline": {"home": 1.0, "away": "n/a"}, "total": {"over": 1.9, "under": 1.9}}}}}]}
    games, lines, skipped = hp_parse.parse_games(body)
    assert lines == [] and skipped == 3        # two bad moneyline prices, plus a total with no line


def test_started_games_are_dropped():
    games, lines, _ = hp_parse.parse_games(BODY)
    now = dt.datetime(2026, 12, 26, 1, 37, tzinfo=UTC)
    g2, l2, dropped = hp_parse.drop_started(games, lines, now)
    assert [g["game_id"] for g in g2] == ["1641448432"] and dropped == 2 and all(x["game_id"] == "1641448432" for x in l2)


load_env()
needs_db = pytest.mark.skipif(not os.environ.get("SUPABASE_DB_URL"), reason="no database configured")


@pytest.fixture()
def conn():
    from office.core.db import connect
    c = connect()
    for t in ("hp_games", "hp_snapshots", "hp_lines"):
        c.execute(f"create temp table {t} (like public.{t} including all)")
    yield c
    c.rollback()
    c.close()


@needs_db
def test_save_snapshot_stores_only_pregame_and_counts_pinnacle(conn):
    from office.sports.nba import hp_store
    now = dt.datetime(2026, 12, 26, 1, 37, tzinfo=UTC)
    r = hp_store.save_snapshot(conn, body=BODY, kind="morning", now=now)
    assert r["games"] == 1 and r["pinnacle_games"] == 0 and r["inplay_dropped"] == 2 and set(r["books"]) == {"betway", "fanduel"}
    assert conn.execute("select count(*) from hp_lines").fetchone()[0] == r["lines"]
    assert conn.execute("select count(*) from hp_games").fetchone()[0] == 1
