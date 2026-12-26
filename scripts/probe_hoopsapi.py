"""ONE request to HoopsAPI (free plan allows 10 per day). Saves the raw answer ONLY on this PC (data/ is git-ignored) and
prints what it contains: books, markets, price format, freshness. Changes nothing else.

    python scripts\\probe_hoopsapi.py
"""
import datetime as dt
import json
import os
import pathlib
import sys
import urllib.error
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from office.core.config import ROOT, load_env  # noqa: E402

URL = "https://hoopsapi.com/api/v1/games?competition=NBA"


def main():
    load_env()
    key = os.environ.get("HOOPSAPI_KEY")
    if not key:
        print("HOOPSAPI_KEY missing from .env")
        return 1
    req = urllib.request.Request(URL, headers={"Authorization": f"Bearer {key}", "Accept": "application/json",
                                               "User-Agent": "cb-office-probe/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            status, headers, raw = r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        print("HTTP error", e.code, e.read()[:300].decode("utf-8", "replace"))
        return 1
    now = dt.datetime.now(dt.timezone.utc)
    out = ROOT / "data" / "external"
    out.mkdir(parents=True, exist_ok=True)
    f = out / f"hoopsapi_probe_{now:%Y%m%dT%H%MZ}.json"
    f.write_bytes(raw)
    print(f"HTTP {status}, {len(raw)} bytes, saved to {f.relative_to(ROOT)} (git-ignored)")
    print("rate-limit headers:", {k: v for k, v in headers.items() if "limit" in k.lower() or "remaining" in k.lower() or "reset" in k.lower()})
    body = json.loads(raw)
    print("top-level keys:", list(body)[:12] if isinstance(body, dict) else f"list of {len(body)}")
    games = body.get("games", []) if isinstance(body, dict) else body
    print("games:", len(games))
    books, markets, ages = {}, {}, []
    for g in games:
        ft = (g.get("periods") or {}).get("ft") or {}
        for bk, mk in ft.items():
            books[bk] = books.get(bk, 0) + 1
            if isinstance(mk, dict):
                for m in mk:
                    markets[m] = markets.get(m, 0) + 1
                cap = mk.get("captured_at")
                if cap:
                    try:
                        t = dt.datetime.fromisoformat(str(cap).replace("Z", "+00:00"))
                        ages.append((now - t).total_seconds() / 60)
                    except ValueError:
                        pass
    print("bookmakers (games covered):", books)
    print("market keys seen:", markets)
    if ages:
        ages.sort()
        print(f"captured_at age in minutes: min {ages[0]:.0f}, median {ages[len(ages)//2]:.0f}, max {ages[-1]:.0f}")
    if games:
        g = games[0]
        print("\nfirst game, field names:", sorted(g))
        print({k: g[k] for k in g if k not in ("periods",) and not isinstance(g[k], (dict, list))})
        ft = (g.get("periods") or {}).get("ft") or {}
        for bk, mk in list(ft.items())[:3]:
            print(" ", bk, json.dumps(mk)[:260])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
