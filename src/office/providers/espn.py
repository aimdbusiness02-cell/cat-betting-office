"""ESPN public JSON (no key). Reachable from GitHub runners, 403 from the home PC."""
from __future__ import annotations

import requests

ESPN = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def fetch_injuries() -> dict:
    r = requests.get(ESPN + "/injuries", headers={"User-Agent": UA}, timeout=30)
    r.raise_for_status()
    return r.json()
