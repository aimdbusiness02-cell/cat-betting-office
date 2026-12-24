"""The Odds API v4 client. The key goes in a header, never in the URL. Callers pass through the budget gateway.
Costs (verified 2026-12-24 from x-requests-last): sports 0, events 0, scores daysFrom=1 2, odds 3 markets 1 region 3."""
from __future__ import annotations

import requests

from office.core.config import env

BASE = "https://api.the-odds-api.com/v4"
SPORT = "basketball_nba"


class OddsApiError(RuntimeError):
    def __init__(self, status: int | None, text: str):
        super().__init__(f"The Odds API HTTP {status}: {text[:150]}")
        self.status = status


def _get(path: str, params: dict) -> tuple[list, dict]:
    try:
        r = requests.get(BASE + path, params=params, headers={"x-api-key": env("ODDS_API_KEY")}, timeout=30)
    except requests.RequestException as e:
        raise OddsApiError(None, type(e).__name__) from None
    if r.status_code != 200:
        raise OddsApiError(r.status_code, r.text)
    usage = {"cost": r.headers.get("x-requests-last"), "used": r.headers.get("x-requests-used"),
             "remaining": r.headers.get("x-requests-remaining")}
    return r.json(), usage


def fetch_events() -> tuple[list, dict]:
    """Upcoming NBA events with tip times. Costs 0 credits."""
    return _get(f"/sports/{SPORT}/events", {"dateFormat": "iso"})


def fetch_scores(days_from: int = 1) -> tuple[list, dict]:
    """Finished and live scores for the last `days_from` days (1-3). Costs 2 credits."""
    return _get(f"/sports/{SPORT}/scores", {"daysFrom": days_from, "dateFormat": "iso"})


def fetch_odds(markets: str = "h2h,spreads,totals") -> tuple[list, dict]:
    """Current prices for all upcoming events. Costs 1 credit per market (region us)."""
    return _get(f"/sports/{SPORT}/odds", {"regions": "us", "markets": markets, "oddsFormat": "decimal",
                                          "dateFormat": "iso"})


def cost_of(usage: dict, fallback: float) -> tuple[float, bool]:
    try:
        return float(usage["cost"]), False
    except (KeyError, TypeError, ValueError):
        return float(fallback), True
