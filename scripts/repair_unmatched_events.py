"""One-off repair: re-match provider events whose team names could not be matched earlier
(e.g. 'Trailblazers'), then link them to games. Database only, no provider call.

    python scripts/repair_unmatched_events.py
"""
from office.core.db import connect
from office.jobs import link_events
from office.sports.nba.odds_parse import match_team


def main() -> int:
    with connect() as conn:
        teams = [(r[0], r[1]) for r in conn.execute("select team_id, name from teams where sport='nba'")]
        rows = conn.execute(
            "select provider, provider_event_id, home_name, away_name from provider_events"
            " where home_team_id is null or away_team_id is null").fetchall()
        fixed = 0
        for prov, eid, hn, an in rows:
            h, a = match_team(hn, teams), match_team(an, teams)
            print(f"{eid}: {an} @ {hn} -> away={a} home={h}")
            if h and a:
                conn.execute("update provider_events set home_team_id=%s, away_team_id=%s"
                             " where provider=%s and provider_event_id=%s", (h, a, prov, eid))
                fixed += 1
        conn.commit()
    print(f"unmatched events: {len(rows)} | repaired: {fixed}")
    return link_events.main()


if __name__ == "__main__":
    raise SystemExit(main())
