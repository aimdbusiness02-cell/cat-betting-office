"""Sync the season schedule from the NBA CDN into `games`. RUNS ON GITHUB (the PC is blocked).

New games are inserted. Existing games only get tip-off time, date, a monotonic status
(a final game never goes back) and the neutral flag; home/away and scores stay as the stats backfill set them."""
from __future__ import annotations

import json

from office.core.db import connect
from office.core.events import emit
from office.gateway import budget
from office.providers import nba_cdn
from office.sports.nba.schedule import parse_schedule

UPSERT = (
    "insert into games (game_id, sport, season, game_date_et, tipoff_utc, home_team_id, away_team_id,"
    " status, neutral_site, home_score, away_score, updated_at) values "
    "(%(game_id)s,'nba',%(season)s,%(game_date_et)s,%(tipoff_utc)s,%(home_team_id)s,%(away_team_id)s,"
    "%(status)s,%(neutral_site)s,%(home_score)s,%(away_score)s, now()) "
    "on conflict (game_id) do update set tipoff_utc=excluded.tipoff_utc, game_date_et=excluded.game_date_et,"
    " status = case when games.status='final' then 'final' else excluded.status end,"
    " neutral_site = games.neutral_site or excluded.neutral_site, updated_at = now()"
)


def main() -> int:
    data = nba_cdn.fetch_schedule()
    with connect() as conn:
        budget.record(conn, "nba_cdn", units=1, ok=True, department="stats")
        known = {r[0] for r in conn.execute("select team_id from teams")}
        before = conn.execute("select count(*) from games").fetchone()[0]
        games, problems, skipped = parse_schedule(data, known)
        with conn.cursor() as cur:
            cur.executemany(UPSERT, games)
        after = conn.execute("select count(*) from games").fetchone()[0]
        by_status = {}
        for g in games:
            by_status[g["status"]] = by_status.get(g["status"], 0) + 1
        emit(conn, agent="schedule_clerk", department="stats", action="sync_schedule", state="working",
             message=f"Schedule: {len(games)} games parsed, {after - before} new",
             payload={"parsed": len(games), "new": after - before, "skipped": skipped,
                      "problems": problems[:20]})
        conn.commit()
    print(f"parsed={len(games)} new_rows={after - before} total_games={after}")
    print("by status:", json.dumps(by_status), "| skipped:", json.dumps(skipped))
    print(f"problems: {len(problems)}")
    for p in problems[:8]:
        print("   ", p)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
