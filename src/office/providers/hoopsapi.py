"""HoopsAPI client (free plan: 10 requests a day, resets at midnight UTC; terms read 2026-12-26). The key goes in a
header, never in the URL. One call returns every upcoming NBA game with every book, so one call = one snapshot."""
from __future__ import annotations

import requests

from office.core.config import env

URL = "https://hoopsapi.com/api/v1/games"


class HoopsApiError(RuntimeError):
    def __init__(self, status: int | None, text: str):
        super().__init__(f"HoopsAPI HTTP {status}: {text[:150]}")
        self.status = status


def fetch_games() -> tuple[dict, dict]:
    """Returns (body, usage). usage['cost'] is 1 request."""
    try:
        r = requests.get(URL, params={"competition": "NBA"}, timeout=30,
                         headers={"Authorization": f"Bearer {env('HOOPSAPI_KEY')}", "Accept": "application/json"})
    except requests.RequestException as e:
        raise HoopsApiError(None, type(e).__name__) from None
    if r.status_code != 200:
        raise HoopsApiError(r.status_code, r.text)
    return r.json(), {"cost": 1}
