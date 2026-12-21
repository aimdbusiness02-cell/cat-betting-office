"""Fetch box scores (live feed) for FINAL games that have no stats yet. RUNS ON GITHUB.
Capped per run so one run never hammers the feed; the next run continues."""
from __future__ import annotations

import time

from office.core.db import connect
from office.core.events import emit
from office.gateway import budget
from office.providers import nba_cdn
from office.sports.nba.boxscore import parse_boxscore

LIMIT = 40


def main() -> int:
    saved, problems = 0, []
    with connect() as conn:
        todo = conn.execute(
            "select game_id, home_team_id, away_team_id, home_score, away_score from games g"
            " where status='final' and not exists (select 1 from game_team_stats s where s.game_id=g.game_id)"
            " order by tipoff_utc limit %s", (LIMIT,)).fetchall()
        for gid, h, a, hs, as_ in todo:
            game = dict(game_id=gid, home_team_id=h, away_team_id=a, home_score=hs, away_score=as_)
            try:
                box = nba_cdn.fetch_boxscore(gid)
                budget.record(conn, "nba_cdn", units=1, ok=True, department="stats")
            except Exception as e:  # noqa: BLE001
                budget.record(conn, "nba_cdn", units=1, ok=False, department="stats")
                problems.append(f"{gid}: fetch failed ({type(e).__name__})")
                continue
            rows, probs = parse_boxscore(box, game)
            problems += probs
            if rows:
                with conn.cursor() as cur:
                    cur.executemany(
                        "insert into game_team_stats (game_id, team_id, pts, fga, fta, oreb, tov, poss_est, source)"
                        " values (%(game_id)s,%(team_id)s,%(pts)s,%(fga)s,%(fta)s,%(oreb)s,%(tov)s,%(poss_est)s,"
                        "%(source)s) on conflict (game_id, team_id) do nothing", rows)
                    by_team = {r["team_id"]: r["pts"] for r in rows}
                    cur.execute("update games set home_score=%s, away_score=%s where game_id=%s"
                                " and home_score is null", (by_team[h], by_team[a], gid))
                saved += 1
            time.sleep(0.6)
        emit(conn, agent="stats_collector", department="stats", action="sync_results", state="working",
             message=f"Box scores: {saved} of {len(todo)} games saved", payload={"problems": problems[:20]})
        conn.commit()
    print(f"games needing stats: {len(todo)} | saved: {saved} | problems: {len(problems)}")
    for p in problems[:8]:
        print("   ", p)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
