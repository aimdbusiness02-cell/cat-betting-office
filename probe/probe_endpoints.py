#!/usr/bin/env python3
"""Phase 0 probe v2: can the CLOUD pipeline get schedule, results, box scores and injuries?

Run on GitHub Actions (probe.yml). Needs: pip install nba_api requests
Prints no keys and no IP address.
"""
import json
import platform
import sys
import time
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
PLAIN = {"User-Agent": UA, "Accept": "application/json"}
ESPN = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
WANT = ["points", "fieldGoalsAttempted", "freeThrowsAttempted",
        "reboundsOffensive", "turnovers"]
state = {}


def get_json(url, headers=None, timeout=20):
    import requests
    r = requests.get(url, headers=headers or PLAIN, timeout=timeout)
    r.raise_for_status()
    return r.json()


def run(name, fn):
    t0 = time.time()
    try:
        info, ok = fn(), True
    except Exception as e:
        info, ok = type(e).__name__ + ": " + str(e)[:140], False
    return {"name": name, "ok": ok, "seconds": round(time.time() - t0, 2), "info": info}


def t_scoreboard():
    from nba_api.live.nba.endpoints import scoreboard
    games = scoreboard.ScoreBoard(timeout=20).games.get_dict()
    state["final_ids"] = [g["gameId"] for g in games if g.get("gameStatus") == 3]
    first = games[0]["gameId"] if games else None
    return f"{len(games)} games today, {len(state['final_ids'])} final, first id {first}"


def box(game_id):
    def f():
        from nba_api.live.nba.endpoints import boxscore
        g = boxscore.BoxScore(game_id=game_id, timeout=20).get_dict()["game"]
        st = g["homeTeam"]["statistics"]
        have = [k for k in WANT if k in st]
        return (f"{game_id} status={g.get('gameStatusText')!r} "
                f"fields {len(have)}/{len(WANT)}: {have}")
    return f


def t_box_today():
    ids = state.get("final_ids")
    if not ids:
        raise RuntimeError("no final game on today's scoreboard to test")
    return box(ids[0])()


def t_odds():
    from nba_api.live.nba.endpoints import odds
    d = odds.Odds(timeout=20).get_dict()
    return f"top-level keys {list(d)[:6]}, games={len(d.get('games', []))}"


def t_schedule():
    from nba_api.live.nba.library.http import NBALiveHTTP
    h = dict(getattr(NBALiveHTTP, "headers", None) or {})
    if not h:
        names = [a for a in dir(NBALiveHTTP) if not a.startswith("_")]
        raise RuntimeError(f"no headers attr; attrs={names}")
    d = get_json("https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json", h, 25)
    dates = d["leagueSchedule"]["gameDates"]
    return f"{len(dates)} game dates; header names {sorted(h)}"


def t_espn_day():
    d = get_json(ESPN + "/scoreboard?dates=20261215")
    ev = d.get("events", [])
    state["espn_event"] = ev[0]["id"] if ev else None
    return f"{len(ev)} events on 2026-12-15"


def t_espn_hist():
    d = get_json(ESPN + "/scoreboard?dates=20250115")
    return f"{len(d.get('events', []))} events on 2025-01-15"


def t_espn_box():
    eid = state.get("espn_event")
    if not eid:
        raise RuntimeError("no ESPN event id from previous step")
    d = get_json(ESPN + f"/summary?event={eid}")
    teams = d.get("boxscore", {}).get("teams", [])
    names = [s.get("name") for s in teams[0].get("statistics", [])] if teams else []
    return f"event {eid}: {len(teams)} teams, stat names {names[:20]}"


def t_espn_inj():
    d = get_json(ESPN + "/injuries")
    teams = d.get("injuries", [])
    n = sum(len(t.get("injuries", [])) for t in teams)
    return f"{len(teams)} teams, {n} injury entries"


def main():
    steps = [
        ("nba_api live ScoreBoard", t_scoreboard),
        ("nba_api live BoxScore (today final)", t_box_today),
        ("nba_api live BoxScore 2024-25 g1", box("0022400001")),
        ("nba_api live BoxScore 2025-26 g1", box("0022500001")),
        ("nba_api live Odds", t_odds),
        ("cdn schedule w/ nba_api headers", t_schedule),
        ("ESPN scoreboard 2026-12-15", t_espn_day),
        ("ESPN scoreboard 2025-01-15", t_espn_hist),
        ("ESPN game summary/box score", t_espn_box),
        ("ESPN injuries", t_espn_inj),
    ]
    results = [run(n, f) for n, f in steps]
    print(f"Python {platform.python_version()} on {platform.system()}")
    print("-" * 78)
    for r in results:
        print(f'{"OK  " if r["ok"] else "FAIL"} {r["name"]:<38} {r["seconds"]:>6}s  {r["info"]}')
    print("-" * 78)
    print("PROBE_JSON:", json.dumps(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())