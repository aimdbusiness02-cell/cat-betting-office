"""Print the SHAPE (keys and one trimmed sample) of the cloud-reachable feeds we will ingest.
Runs on the GitHub runner. Prints no secrets and uses no API keys."""
import datetime as dt
import json
import traceback

import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
ESPN = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"


def show(obj, n=900):
    s = json.dumps(obj, default=str)
    return s if len(s) <= n else s[:n] + f"... [+{len(s) - n} chars]"


def section(title, fn):
    print("\n" + "=" * 78 + f"\n{title}")
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        print(f"  FAILED: {type(e).__name__}: {str(e)[:200]}")
        traceback.print_exc(limit=2)


def schedule():
    from nba_api.live.nba.library.http import NBALiveHTTP
    h = dict(getattr(NBALiveHTTP, "headers", None) or {})
    d = requests.get("https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json",
                     headers=h, timeout=30).json()
    ls = d["leagueSchedule"]
    print("leagueSchedule keys:", [k for k in ls if k != "gameDates"], "| gameDates:", len(ls["gameDates"]))
    print("gameDates[0] keys:", list(ls["gameDates"][0].keys()))
    today = dt.datetime.now(dt.timezone.utc).date()
    window = {(today + dt.timedelta(days=i)).strftime("%m/%d/%Y") for i in range(-1, 4)}
    shown = False
    for gd in ls["gameDates"]:
        if gd["gameDate"].split(" ")[0] in window:
            gs = gd["games"]
            print(f"  gameDate={gd['gameDate']!r} games={len(gs)} statuses={sorted({g.get('gameStatus') for g in gs})}")
            if gs and not shown:
                shown = True
                print("  game keys:", sorted(gs[0].keys()))
                print("  sample game:", show(gs[0], 1400))
    # any entries whose game id does not look like a regular-season id?
    kinds = {}
    for gd in ls["gameDates"]:
        for g in gd["games"]:
            kinds[str(g.get("gameId"))[:3]] = kinds.get(str(g.get("gameId"))[:3], 0) + 1
    print("game id prefixes (002=regular season, 001=preseason, 004=playoffs, 005/006=cup/play-in):", kinds)


def espn_injuries():
    d = requests.get(ESPN + "/injuries", headers={"User-Agent": UA}, timeout=30).json()
    print("top keys:", list(d.keys()))
    teams = d["injuries"]
    print("team entry keys:", sorted(teams[0].keys()), "| name:", teams[0].get("displayName"))
    inj = teams[0]["injuries"][0]
    print("injury keys:", sorted(inj.keys()))
    print("sample injury:", show(inj, 1100))
    print("status values:", sorted({i.get("status") for t in teams for i in t["injuries"]}))


def espn_scoreboard():
    today = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d")
    d = requests.get(ESPN + f"/scoreboard?dates={today}", headers={"User-Agent": UA}, timeout=30).json()
    ev = d.get("events", [])
    print("events today (UTC date):", len(ev))
    if ev:
        e = ev[0]
        print("event keys:", sorted(e.keys()))
        c = e["competitions"][0]
        print("competition keys:", sorted(c.keys()))
        for t in c["competitors"]:
            print("  competitor:", t.get("homeAway"), "| team:", show(t.get("team"), 300))
        print("event date/status:", e.get("date"), show(e.get("status"), 250))


def live_odds():
    from nba_api.live.nba.endpoints import odds
    d = odds.Odds(timeout=30).get_dict()
    print("top keys:", list(d.keys()))
    games = d.get("games", [])
    print("games:", len(games))
    if games:
        print("sample game:", show(games[0], 1500))


section("1. NBA schedule JSON (cdn, nba_api headers)", schedule)
section("2. ESPN injuries", espn_injuries)
section("3. ESPN scoreboard (today UTC)", espn_scoreboard)
section("4. nba_api live Odds feed", live_odds)
print("\nDone.")
