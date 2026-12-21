"""TheRundown v2 client. Key goes in a header, never in the URL. Callers must pass through the gateway."""
from __future__ import annotations

import datetime as dt

import requests

from office.core.config import env

BASE = "https://therundown.io/api/v2"
NBA_SPORT_ID = 4
_NOISE = {"date", "content-type", "content-length", "content-encoding", "cache-control", "vary",
          "server", "connection", "last-modified", "etag", "transfer-encoding"}
_KEYWORDS = ("data", "rate", "limit", "remaining", "usage", "point", "request", "credit", "used",
             "reset", "cost")


class RundownError(RuntimeError):
    def __init__(self, status: int | None, text: str):
        super().__init__(f"TheRundown HTTP {status}: {text[:150]}")
        self.status = status


def usage_headers(headers) -> dict:
    return {k: v for k, v in headers.items()
            if k.lower() not in _NOISE and any(w in k.lower() for w in _KEYWORDS)}


def fetch_events(day: dt.date, affiliate_ids: list[int]) -> tuple[dict, dict]:
    """One call = one UTC date. Returns (body, usage_headers)."""
    try:
        r = requests.get(
            f"{BASE}/sports/{NBA_SPORT_ID}/events/{day.isoformat()}",
            params={"market_ids": "1,2,3", "main_line": "true", "hide_closed": "true",
                    "affiliate_ids": ",".join(map(str, affiliate_ids))},
            headers={"X-TheRundown-Key": env("THERUNDOWN_API_KEY")}, timeout=30)
    except requests.RequestException as e:
        raise RundownError(None, type(e).__name__) from None
    if r.status_code != 200:
        raise RundownError(r.status_code, r.text)
    return r.json(), usage_headers(r.headers)


def call_cost(headers: dict, header_name: str, fallback: float) -> tuple[float, bool]:
    """Cost of one call from the provider's usage header. Returns (units, estimated?)."""
    hl = {k.lower(): v for k, v in headers.items()}
    try:
        return float(hl[header_name.lower()]), False
    except (KeyError, TypeError, ValueError):
        return float(fallback), True
