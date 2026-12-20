"""Seed the 30 NBA teams from nba_api's built-in static list (offline, no network call)."""
from __future__ import annotations

from nba_api.stats.static import teams as static_teams

from office.core.db import connect
from office.core.events import emit


def seed() -> int:
    rows = static_teams.get_teams()
    with connect() as conn:
        for t in rows:
            conn.execute(
                "insert into teams (team_id, sport, abbr, name) values (%s,'nba',%s,%s) "
                "on conflict (team_id) do update set abbr=excluded.abbr, name=excluded.name",
                (str(t["id"]), t["abbreviation"], t["full_name"]),
            )
        emit(conn, agent="schedule_clerk", department="stats", action="seed_teams", state="working",
             message=f"Loaded {len(rows)} teams", payload={"n": len(rows)})
        conn.commit()
    return len(rows)


if __name__ == "__main__":
    print(f"teams upserted: {seed()}")
