"""Link TheRundown events to our games (by teams + tip-off time) and back-fill odds_lines.game_id."""
from __future__ import annotations

import datetime as dt

from office.core.db import connect
from office.core.events import emit
from office.sports.nba.linking import choose_game


def main() -> int:
    with connect() as conn:
        evs = conn.execute(
            "select provider, provider_event_id, home_team_id, away_team_id, event_date_utc, home_name, away_name"
            " from provider_events where game_id is null").fetchall()
        linked, problems = 0, []
        if evs:
            lo = min(e[4] for e in evs) - dt.timedelta(hours=12)
            hi = max(e[4] for e in evs) + dt.timedelta(hours=12)
            games = [dict(game_id=r[0], home_team_id=r[1], away_team_id=r[2], neutral_site=r[3], tipoff_utc=r[4])
                     for r in conn.execute(
                         "select game_id, home_team_id, away_team_id, neutral_site, tipoff_utc from games"
                         " where tipoff_utc between %s and %s", (lo, hi))]
            for prov, eid, h, a, when, hn, an in evs:
                if h is None or a is None:
                    problems.append(f"{eid}: teams not matched, cannot link ({an} @ {hn})")
                    continue
                gid = choose_game(h, a, when, games)
                if gid is None:
                    problems.append(f"{eid}: no unique game for {an} @ {hn} near {when:%Y-%m-%d %H:%MZ}")
                    continue
                conn.execute("update provider_events set game_id=%s where provider=%s and provider_event_id=%s",
                             (gid, prov, eid))
                conn.execute("insert into game_provider_ids (provider, provider_event_id, game_id)"
                             " values (%s,%s,%s) on conflict do nothing", (prov, eid, gid))
                conn.execute("update odds_lines set game_id=%s where provider_event_id=%s and game_id is null",
                             (gid, eid))
                linked += 1
        # Later snapshots add new lines for events that are already linked. Give those lines their game too.
        filled = conn.execute(
            "update odds_lines o set game_id = pe.game_id from provider_events pe"
            " where o.provider_event_id = pe.provider_event_id and o.game_id is null"
            " and pe.game_id is not null").rowcount
        emit(conn, agent="odds_clerk", department="stats", action="link_events", state="working",
             message=f"Linked {linked} of {len(evs)} unlinked odds events", payload={"problems": problems[:20]})
        conn.commit()
    print(f"unlinked events: {len(evs)} | linked now: {linked} | lines filled: {filled} | problems: {len(problems)}")
    for p in problems[:8]:
        print("   ", p)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
