"""Record ESPN injury-list changes (append-only observations stamped with OUR fetch time)."""
from __future__ import annotations

from office.core.db import connect
from office.core.events import emit
from office.gateway import budget
from office.providers import espn
from office.sports.nba.injuries import diff_observations, parse_injuries
from office.sports.nba.teams_match import build_index


def main() -> int:
    data = espn.fetch_injuries()
    with connect() as conn:
        budget.record(conn, "espn", units=1, ok=True, department="research")
        index = build_index([(r[0], r[1]) for r in conn.execute("select team_id, name from teams")])
        rows, problems = parse_injuries(data, index)
        latest = {(r[0], r[1]): (r[2], r[3]) for r in conn.execute(
            "select distinct on (team_id, player_name) team_id, player_name, status, note from injuries"
            " where source='espn' order by team_id, player_name, observed_at desc")}
        new = diff_observations(rows, latest)
        with conn.cursor() as cur:
            cur.executemany(
                "insert into injuries (team_id, player_name, status, note, source) values (%s,%s,%s,%s,'espn')",
                [(r["team_id"], r["player_name"], r["status"], r["note"]) for r in new])
        emit(conn, agent="injury_scout", department="research", action="sync_injuries", state="working",
             message=f"Injuries: {len(rows)} listed, {len(new)} changes", payload={"problems": problems[:20]})
        conn.commit()
    print(f"listed={len(rows)} changes_written={len(new)} problems={len(problems)}")
    for p in problems[:8]:
        print("   ", p)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
