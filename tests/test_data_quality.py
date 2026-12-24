"""Data-quality checks against the real database. Skipped if no DB is configured."""
import os

import pytest

from office.core.config import load_env

load_env()
pytestmark = pytest.mark.skip(reason="retired data layer: the tables are quarantined (migration 0007), see docs/COMPLIANCE.md")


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


# ---- odds consistency: catches swapped home/away or over/under in the parser ----

def _n(conn, sql):
    return conn.execute(sql).fetchone()[0]


def test_odds_overround_in_plausible_range(conn):
    bad = _n(conn, """select count(*) from (
        select sum(1/price_decimal) s from odds_lines
        group by snapshot_id, provider_event_id, book, market having count(*)=2) t
        where s < 1.0 or s > 1.12""")
    assert bad == 0


def test_spread_lines_are_mirror_images_and_totals_share_one_line(conn):
    assert _n(conn, """select count(*) from (select sum(line) s from odds_lines where market='spreads'
        group by snapshot_id, provider_event_id, book having count(*)=2) t where abs(s) > 1e-9""") == 0
    assert _n(conn, """select count(*) from (select min(line) a, max(line) b from odds_lines
        where market='totals' group by snapshot_id, provider_event_id, book having count(*)=2) t
        where a <> b""") == 0


def test_moneyline_favorite_matches_spread_sign(conn):
    """If home is the moneyline favorite its spread must not be positive (and vice versa).

    Only checked for spreads of 3+ points. Under that (near pick'em) one book's moneyline can
    legitimately lean the other way: seen 2026-12-20 OKC@ATL, FanDuel ML vs its own -1.5 spread,
    while the other two books agreed. Swapped home/away would fail on every book, not one."""
    bad = _n(conn, """select count(*) from odds_lines hm
        join odds_lines am on am.snapshot_id=hm.snapshot_id and am.provider_event_id=hm.provider_event_id
             and am.book=hm.book and am.market='h2h' and am.side='away'
        join odds_lines sp on sp.snapshot_id=hm.snapshot_id and sp.provider_event_id=hm.provider_event_id
             and sp.book=hm.book and sp.market='spreads' and sp.side='home'
        where hm.market='h2h' and hm.side='home' and abs(sp.line) >= 3
          and ((hm.price_decimal < am.price_decimal and sp.line > 0)
            or (hm.price_decimal > am.price_decimal and sp.line < 0))""")
    assert bad == 0


def test_every_priced_event_has_matched_teams(conn):
    assert _n(conn, """select count(*) from provider_events pe where exists
        (select 1 from odds_lines o where o.provider_event_id=pe.provider_event_id)
        and (home_team_id is null or away_team_id is null)""") == 0


def test_no_odds_line_of_a_linked_event_lacks_its_game(conn):
    assert _n(conn, """select count(*) from odds_lines o join provider_events pe
        on pe.provider_event_id=o.provider_event_id
        where o.game_id is null and pe.game_id is not null""") == 0
