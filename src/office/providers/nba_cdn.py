"""NBA CDN feeds. Reachable from GitHub runners, blocked (403) from the home PC (measured 2026-12-19/20)."""
from __future__ import annotations

import requests

SCHEDULE_URL = "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json"


def fetch_schedule() -> dict:
    from nba_api.live.nba.library.http import NBALiveHTTP
    headers = dict(getattr(NBALiveHTTP, "headers", None) or {})
    if not headers:
        raise RuntimeError("nba_api exposes no request headers; cdn.nba.com would answer 403")
    r = requests.get(SCHEDULE_URL, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()
