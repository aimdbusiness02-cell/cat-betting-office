"""Backfill games + team box stats from stats.nba.com (LeagueGameLog). RUN ON YOUR PC ONLY:
stats.nba.com times out from GitHub's cloud runners (measured 2026-12-19).

    python -m office.sports.nba.backfill                       # default seasons
    python -m office.sports.nba.backfill --seasons 2025-26     # one season
    python -m office.sports.nba.backfill --force               # refetch finished seasons too
"""
from __future__ import annotations

import argparse
import time

from office.core.db import connect
from office.core.events import emit
from office.sports.nba.gamelog import parse_game_log

DEFAULT_SEASONS = ["2023-24", "2024-25", "2025-26", "2026-27"]
CURRENT_SEASON = "2026-27"   # always refetched (still in progress)


def fetch_rows(season: str, tries: int = 3) -> list[dict]:
    from nba_api.stats.endpoints import leaguegamelog
    last = None
    for i in range(tries):
        try:
            df = leaguegamelog.LeagueGameLog(
                season=season, player_or_team_abbreviation="T", timeout=90
            ).get_data_frames()[0]
            return df.to_dict("records")
        except Exception as e:  # noqa: BLE001
            last = e
            print(f"  attempt {i + 1}/{tries} failed: {type(e).__name__}")
            time.sleep(8 * (i + 1))
    raise RuntimeError(f"LeagueGameLog {season} failed: {last}")


def compare_with_live(conn, stats) -> tuple[list[str], int]:
    """Before stats.nba.com rows overwrite live-feed rows, check the two sources agree."""
    live = {(r[0], r[1]): r[2:] for r in conn.execute(
        "select game_id, team_id, pts, fga, fta, oreb, tov from game_team_stats"
        " where source='nba_live_boxscore'")}
    diffs = []
    for r in stats:
        k = (r["game_id"], r["team_id"])
        if k in live and tuple(live[k]) != (r["pts"], r["fga"], r["fta"], r["oreb"], r["tov"]):
            diffs.append(f"{k[0]} team {k[1]}: live {tuple(live[k])} vs stats.nba.com "
                         f"{(r['pts'], r['fga'], r['fta'], r['oreb'], r['tov'])}")
    return diffs, sum(1 for r in stats if (r["game_id"], r["team_id"]) in live)


def save(conn, games, stats) -> None:
    with conn.cursor() as cur:
        cur.executemany(
            "insert into games (game_id, sport, season, game_date_et, home_team_id, away_team_id,"
            " status, neutral_site, home_score, away_score, updated_at) "
            "values (%(game_id)s,'nba',%(season)s,%(game_date_et)s,%(home_team_id)s,%(away_team_id)s,"
            "%(status)s,%(neutral_site)s,%(home_score)s,%(away_score)s, now()) "
            "on conflict (game_id) do update set status=excluded.status, neutral_site=excluded.neutral_site,"
            " home_team_id=excluded.home_team_id, away_team_id=excluded.away_team_id, home_score=excluded.home_score,"
            " away_score=excluded.away_score, game_date_et=excluded.game_date_et, updated_at=now()",
            games)
        cur.executemany(
            "insert into game_team_stats (game_id, team_id, pts, fga, fta, oreb, tov, poss_est, source) "
            "values (%(game_id)s,%(team_id)s,%(pts)s,%(fga)s,%(fta)s,%(oreb)s,%(tov)s,%(poss_est)s,%(source)s) "
            "on conflict (game_id, team_id) do update set pts=excluded.pts, fga=excluded.fga,"
            " fta=excluded.fta, oreb=excluded.oreb, tov=excluded.tov, poss_est=excluded.poss_est,"
            " source=excluded.source",
            stats)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seasons", nargs="+", default=DEFAULT_SEASONS)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    with connect() as conn:
        for season in args.seasons:
            done = conn.execute(
                "select 1 from job_runs where job='backfill_stats' and window_key=%s and status='ok'",
                (season,)).fetchone()
            if done and not args.force and season != CURRENT_SEASON:
                print(f"{season}: already backfilled, skipping (use --force to refetch)")
                continue
            print(f"{season}: fetching from stats.nba.com (can take 15-60 s)...")
            conn.execute(
                "insert into job_runs (job, window_key, status) values ('backfill_stats',%s,'running') "
                "on conflict (job, window_key) do update set started_at=now(), status='running'",
                (season,))
            rows = fetch_rows(season)
            games, stats, problems = parse_game_log(rows, season)
            diffs, compared = compare_with_live(conn, stats)
            if compared:
                print(f"  live-feed vs stats.nba.com: {compared} team rows compared, {len(diffs)} differ")
                for d in diffs[:5]:
                    print("   DIFF:", d)
                if diffs:
                    emit(conn, agent="auditor", department="records", action="source_mismatch", state="working",
                         message=f"{len(diffs)} live-feed rows differ from stats.nba.com", severity="warn",
                         payload={"diffs": diffs[:20]})
            save(conn, games, stats)
            detail = f'{{"rows": {len(rows)}, "games": {len(games)}, "problems": {len(problems)}}}'
            conn.execute(
                "update job_runs set finished_at=now(), status='ok', detail=%s::jsonb "
                "where job='backfill_stats' and window_key=%s", (detail, season))
            emit(conn, agent="stats_collector", department="stats", action="backfill_season",
                 state="working", message=f"{season}: {len(games)} games, {len(stats)} team rows",
                 payload={"season": season, "games": len(games), "problems": problems[:20]})
            conn.commit()
            print(f"{season}: rows={len(rows)} games={len(games)} team_rows={len(stats)} "
                  f"problems={len(problems)}")
            for p in problems[:5]:
                print("   problem:", p)
            time.sleep(5)


if __name__ == "__main__":
    main()
