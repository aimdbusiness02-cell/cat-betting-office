"""Data-quality checks against the real database. Skipped if no DB is configured."""
import os

import pytest

from office.core.config import load_env

load_env()
pytestmark = pytest.mark.skipif(not os.environ.get("SUPABASE_DB_URL"), reason="no database configured")


@pytest.fixture(scope="module")
def conn():
    from office.core.db import connect
    with connect() as c:
        yield c


def test_every_final_game_has_two_stat_rows(conn):
    bad = conn.execute(
        "select count(*) from games g where g.status='final' and "
        "(select count(*) from game_team_stats s where s.game_id=g.game_id) <> 2").fetchone()[0]
    assert bad == 0


def test_no_ties_and_positive_scores(conn):
    bad = conn.execute(
        "select count(*) from games where status='final' and "
        "(home_score = away_score or home_score <= 0 or away_score <= 0)").fetchone()[0]
    assert bad == 0


def test_possessions_plausible(conn):
    lo, hi, n = conn.execute(
        "select min(poss_est), max(poss_est), count(*) from game_team_stats").fetchone()
    if n:
        assert 75 <= lo and hi <= 135


def test_finished_seasons_have_exactly_1230_games(conn):
    rows = conn.execute(
        "select season, count(*) from games group by season having season <> '2026-27'").fetchall()
    for season, n in rows:   # 30 teams x 82 games / 2
        assert n == 1230, (season, n)


def test_neutral_site_games_are_rare(conn):
    rows = conn.execute("select season, count(*) from games where neutral_site group by season").fetchall()
    for season, n in rows:
        assert n <= 15, (season, n)
