#!/usr/bin/env python3
"""Phase 1, measurement 1: what does one odds call cost, and what does the free tier return?

Makes at most 3 TheRundown calls and 1 The Odds API call (3 of your 500 monthly credits).
Reads keys from .env in the repo root. Never prints API keys.
Saves raw responses to data/raw/ (add `data/` to .gitignore).

Usage:  python scripts/measure_odds_cost.py [YYYY-MM-DD]
"""
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
NOISE = {"date", "content-type", "content-length", "content-encoding", "cache-control",
         "vary", "server", "connection", "last-modified", "etag", "transfer-encoding"}
KEYWORDS = ("data", "rate", "limit", "remaining", "usage", "point", "request",
            "credit", "used", "reset", "cost")


def load_env():
    p = ROOT / ".env"
    if not p.exists():
        print("No .env file found in", ROOT)
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def et_today():
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo("America/New_York")).date()
    except Exception:
        return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=5)).date()


def interesting(headers):
    return {k: v for k, v in headers.items()
            if k.lower() not in NOISE and any(w in k.lower() for w in KEYWORDS)}


def shape(obj, depth=0, maxdepth=4):
    pad = "  " * depth
    if depth > maxdepth or not isinstance(obj, dict):
        return
    for k, v in list(obj.items())[:25]:
        if isinstance(v, (list, dict)):
            print(f"{pad}{k}: {type(v).__name__}[{len(v)}]")
            if isinstance(v, dict):
                shape(v, depth + 1, maxdepth)
            elif v and isinstance(v[0], dict):
                shape(v[0], depth + 1, maxdepth)
        else:
            print(f"{pad}{k}: {type(v).__name__} = {str(v)[:40]!r}")


def collect(obj, names, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in names and isinstance(v, (int, str)):
                out.setdefault(k, set()).add(v)
            collect(v, names, out)
    elif isinstance(obj, list):
        for i in obj:
            collect(i, names, out)


def rundown(label, day, extra):
    print("=" * 78)
    print("TheRundown:", label)
    key = os.environ.get("THERUNDOWN_API_KEY", "").strip()
    if not key:
        print("  THERUNDOWN_API_KEY missing in .env")
        return
    url = f"https://therundown.io/api/v2/sports/4/events/{day.isoformat()}"
    params = {"market_ids": "1,2,3", "main_line": "true", "hide_closed": "true"}
    params.update(extra)
    print("  params:", params)
    t0 = time.time()
    try:
        r = requests.get(url, params=params, headers={"X-TheRundown-Key": key}, timeout=30)
    except Exception as e:
        print("  request failed:", type(e).__name__)
        return
    print(f"  HTTP {r.status_code}, {len(r.content)} bytes, {time.time() - t0:.2f}s")
    print("  usage headers:", interesting(r.headers))
    if r.status_code != 200:
        print("  body start:", r.text[:200])
        return
    data = r.json()
    RAW.mkdir(parents=True, exist_ok=True)
    out = RAW / f"rundown_{label}_{day.isoformat()}.json"
    out.write_text(json.dumps(data), encoding="utf-8")
    events = data.get("events") if isinstance(data, dict) else None
    print("  events returned:", len(events) if isinstance(events, list) else "n/a (see shape)")
    ids = {}
    collect(data, {"affiliate_id", "market_id", "affiliate_name"}, ids)
    for k, v in ids.items():
        print(f"  distinct {k}: {sorted(map(str, v))[:20]}")
    print("  response shape (first event):")
    if isinstance(events, list) and events:
        shape(events[0], 2)
    else:
        shape(data, 2)


def odds_api():
    print("=" * 78)
    print("The Odds API: one NBA call (h2h, spreads, totals; region us) = 3 credits")
    key = os.environ.get("ODDS_API_KEY", "").strip()
    if not key:
        print("  ODDS_API_KEY missing in .env")
        return
    url = "https://api.the-odds-api.com/v4/sports/basketball_nba/odds"
    params = {"regions": "us", "markets": "h2h,spreads,totals",
              "oddsFormat": "decimal", "apiKey": key}
    try:
        r = requests.get(url, params=params, timeout=30)
    except Exception as e:
        print("  request failed:", type(e).__name__)
        return
    hdr = {k: v for k, v in r.headers.items() if k.lower().startswith("x-requests")}
    print(f"  HTTP {r.status_code}, {len(r.content)} bytes")
    print("  quota headers:", hdr)
    if r.status_code != 200:
        print("  body start:", r.text[:200].replace(key, "***"))
        return
    data = r.json()
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / f"oddsapi_{dt.date.today().isoformat()}.json").write_text(json.dumps(data), encoding="utf-8")
    books = {}
    for ev in data:
        for b in ev.get("bookmakers", []):
            books[b.get("key")] = books.get(b.get("key"), 0) + 1
    print("  events:", len(data))
    print("  bookmakers (key: events covered):", dict(sorted(books.items())))


def main():
    load_env()
    day = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else et_today()
    print("Date used (US Eastern):", day)
    rundown("A_default_books", day, {})
    rundown("B_with_pinnacle_3_19_23", day, {"affiliate_ids": "3,19,23"})
    rundown("C_draftkings_only", day, {"affiliate_ids": "19"})
    odds_api()
    print("=" * 78)
    print("Done. Raw files are in data/raw/. Paste this whole output into chat (no keys are printed).")


if __name__ == "__main__":
    main()
