#!/usr/bin/env python3
"""Phase 0 probe: which NBA / odds endpoints answer from THIS machine's network?

Run it twice and compare: (1) on your PC, (2) on GitHub Actions (probe.yml).
Standard library only. Never prints API keys or your IP address.

Optional env vars (only if you have signed up; all are free, no card):
  ODDS_API_KEY   -> calls GET /v4/sports (costs 0 credits) and shows quota headers
  BDL_API_KEY    -> calls BALLDONTLIE /v1/teams
"""
import json
import os
import platform
import sys
import time
import urllib.error
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
NBA_STATS_HEADERS = {
    "User-Agent": UA,
    "Referer": "https://www.nba.com/",
    "Origin": "https://www.nba.com",
    "Accept": "application/json, text/plain, */*",
    "x-nba-stats-origin": "stats",
    "x-nba-stats-token": "true",
}
PLAIN_HEADERS = {"User-Agent": UA, "Accept": "application/json"}

STATS_URL = ("https://stats.nba.com/stats/leaguegamelog?Counter=0&DateFrom=&DateTo="
             "&Direction=DESC&LeagueID=00&PlayerOrTeam=T&Season=2025-26"
             "&SeasonType=Regular+Season&Sorter=DATE")


def probe(name, url, headers, timeout=15, keep_headers=(), secret=False):
    t0 = time.time()
    res = {"name": name, "ok": False, "status": None, "seconds": None,
           "bytes": 0, "json": False, "error": None, "headers": {}}
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            res["status"] = r.status
            res["bytes"] = len(body)
            for h in keep_headers:
                v = r.headers.get(h)
                if v is not None:
                    res["headers"][h] = v
            try:
                json.loads(body)
                res["json"] = True
            except ValueError:
                pass
            res["ok"] = res["status"] == 200 and res["json"]
    except urllib.error.HTTPError as e:
        res["status"] = e.code
        res["error"] = f"HTTPError {e.code}"
        if not secret:
            try:
                res["error"] += " body=" + repr(e.read(120).decode("utf-8", "replace"))
            except Exception:
                pass
    except Exception as e:  # timeouts, resets, DNS, TLS
        res["error"] = type(e).__name__ + (": " + str(e)[:80] if not secret else "")
    res["seconds"] = round(time.time() - t0, 2)
    return res


def nba_api_check():
    out = {"name": "nba_api LeagueGameLog", "ok": False, "error": None, "seconds": None, "rows": None}
    t0 = time.time()
    try:
        from nba_api.stats.endpoints import leaguegamelog
        df = leaguegamelog.LeagueGameLog(season="2025-26", player_or_team_abbreviation="T",
                                         timeout=20).get_data_frames()[0]
        out["ok"] = True
        out["rows"] = int(len(df))
    except ImportError:
        out["error"] = "nba_api not installed (pip install nba_api) - skipped"
    except Exception as e:
        out["error"] = type(e).__name__ + ": " + str(e)[:80]
    out["seconds"] = round(time.time() - t0, 2)
    return out


def probe_requests(name, url, headers, timeout=15):
    """Same GET but with the `requests` library (what nba_api uses)."""
    out = {"name": name, "ok": False, "status": None, "seconds": None,
           "bytes": 0, "json": False, "error": None, "headers": {}}
    t0 = time.time()
    try:
        import requests
        r = requests.get(url, headers=headers, timeout=timeout)
        out["status"] = r.status_code
        out["bytes"] = len(r.content)
        try:
            r.json()
            out["json"] = True
        except ValueError:
            pass
        out["ok"] = r.status_code == 200 and out["json"]
        if not out["ok"]:
            out["error"] = f"HTTP {r.status_code} body={r.text[:120]!r}"
    except ImportError:
        out["error"] = "requests not installed - skipped"
    except Exception as e:
        out["error"] = type(e).__name__ + ": " + str(e)[:80]
    out["seconds"] = round(time.time() - t0, 2)
    return out


def nba_live_check():
    out = {"name": "nba_api live ScoreBoard", "ok": False, "error": None,
           "seconds": None, "rows": None}
    t0 = time.time()
    try:
        from nba_api.live.nba.endpoints import scoreboard
        games = scoreboard.ScoreBoard(timeout=20).games.get_dict()
        out["ok"] = True
        out["rows"] = len(games)
    except ImportError:
        out["error"] = "nba_api not installed - skipped"
    except Exception as e:
        out["error"] = type(e).__name__ + ": " + str(e)[:80]
    out["seconds"] = round(time.time() - t0, 2)
    return out


def network_label():
    try:
        r = urllib.request.urlopen(urllib.request.Request(
            "https://ipinfo.io/json", headers=PLAIN_HEADERS), timeout=10)
        d = json.loads(r.read())
        return f'{d.get("org", "?")} / {d.get("country", "?")}'
    except Exception as e:
        return "unknown (" + type(e).__name__ + ")"


def main():
    results = []
    results.append(probe("cdn.nba.com scoreboard",
                         "https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json",
                         PLAIN_HEADERS))
    results.append(probe("cdn.nba.com season schedule",
                         "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json",
                         PLAIN_HEADERS, timeout=25))
    results.append(probe("cdn.nba.com boxscore 2024-25 g1",
                         "https://cdn.nba.com/static/json/liveData/boxscore/boxscore_0022400001.json",
                         PLAIN_HEADERS))
    results.append(probe("cdn.nba.com boxscore 2025-26 g1",
                         "https://cdn.nba.com/static/json/liveData/boxscore/boxscore_0022500001.json",
                         PLAIN_HEADERS))
    results.append(probe("stats.nba.com leaguegamelog (raw)", STATS_URL, NBA_STATS_HEADERS, timeout=20))
    results.append(nba_api_check())
    results.append(probe("ESPN scoreboard",
                         "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard",
                         PLAIN_HEADERS))
    results.append(probe("ESPN injuries (candidate, unverified)",
                         "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries",
                         PLAIN_HEADERS))

    results.append(probe_requests(
        "cdn.nba.com scoreboard (requests)",
        "https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json",
        PLAIN_HEADERS))
    results.append(probe_requests(
        "cdn.nba.com schedule (requests)",
        "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json",
        PLAIN_HEADERS, timeout=25))
    results.append(probe_requests(
        "ESPN scoreboard (requests)",
        "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard",
        PLAIN_HEADERS))
    results.append(nba_live_check())

    k = os.environ.get("ODDS_API_KEY", "").strip()
    if k:
        results.append(probe("The Odds API /v4/sports (0 credits)",
                             f"https://api.the-odds-api.com/v4/sports?apiKey={k}",
                             PLAIN_HEADERS, keep_headers=("x-requests-remaining", "x-requests-used"),
                             secret=True))
    k = os.environ.get("BDL_API_KEY", "").strip()
    if k:
        h = dict(PLAIN_HEADERS)
        h["Authorization"] = k
        results.append(probe("BALLDONTLIE /v1/teams", "https://api.balldontlie.io/v1/teams", h,
                             secret=True))

    print(f"Python {platform.python_version()} on {platform.system()}")
    print("Network:", network_label())
    print("-" * 78)
    for r in results:
        flag = "OK  " if r["ok"] else "FAIL"
        extra = r.get("error") or f'HTTP {r.get("status")}, {r.get("bytes")} bytes'
        if r.get("rows") is not None:
            extra = f'{r["rows"]} rows'
        print(f'{flag} {r["name"]:<42} {str(r["seconds"]) + "s":>7}  {extra}')
        if r.get("headers"):
            print("       headers:", r["headers"])
    print("-" * 78)
    print("PROBE_JSON:", json.dumps(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())