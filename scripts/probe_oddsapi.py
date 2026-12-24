"""One-off probe of The Odds API (uses about 5 of your 500 monthly credits). Prints costs and shapes only.
Stores nothing and prints no key.   python scripts\\probe_oddsapi.py
Checks: (1) /sports is free, (2) /events (NBA schedule with tip times) is free, (3) /scores?daysFrom=1 costs 2,
(4) /odds with h2h,spreads,totals costs 3. Credit costs are read from the x-requests-last header."""
import sys
import pathlib

import requests

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from office.core.config import env  # noqa: E402

BASE = "https://api.the-odds-api.com/v4"
H = {"x-api-key": env("ODDS_API_KEY")}


def call(label, path, params=None):
    r = requests.get(BASE + path, headers=H, params=params or {}, timeout=30)
    print(f"\n[{label}] HTTP {r.status_code}  cost(x-requests-last)={r.headers.get('x-requests-last')}  "
          f"used={r.headers.get('x-requests-used')}  remaining={r.headers.get('x-requests-remaining')}")
    if r.status_code != 200:
        print("   body:", r.text[:200])
        return None
    return r.json()


sports = call("sports", "/sports")
if sports:
    nba = [s for s in sports if s.get("key") == "basketball_nba"]
    print("   basketball_nba listed:", bool(nba), nba[0].get("active") if nba else None)

ev = call("events", "/sports/basketball_nba/events", {"dateFormat": "iso"})
if ev is not None:
    print(f"   events returned: {len(ev)}; fields: {sorted(ev[0].keys()) if ev else '-'}")
    for e in ev[:4]:
        print("   ", e.get("commence_time"), "|", e.get("away_team"), "@", e.get("home_team"))

sc = call("scores daysFrom=1", "/sports/basketball_nba/scores", {"daysFrom": 1, "dateFormat": "iso"})
if sc is not None:
    print(f"   score rows: {len(sc)}")
    for e in sc[:3]:
        print("   ", e.get("commence_time"), "|", e.get("away_team"), "@", e.get("home_team"),
              "| completed:", e.get("completed"), "| scores:", e.get("scores"))

od = call("odds h2h+spreads+totals", "/sports/basketball_nba/odds",
          {"regions": "us", "markets": "h2h,spreads,totals", "oddsFormat": "decimal", "dateFormat": "iso"})
if od is not None:
    print(f"   events with odds: {len(od)}")
    if od:
        bks = sorted({b["key"] for e in od for b in e.get("bookmakers", [])})
        print("   bookmakers seen:", bks)
        e = od[0]
        print("   sample:", e.get("away_team"), "@", e.get("home_team"))
        for b in e.get("bookmakers", [])[:2]:
            print("    ", b["key"], "last_update", b.get("last_update"),
                  [(m["key"], [(o["name"], o.get("point"), o["price"]) for o in m["outcomes"]]) for m in b["markets"]])
