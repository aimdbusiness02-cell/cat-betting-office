"""Pure parsing of HoopsAPI payloads (no network, no database).

Shape (seen 2026-12-26): {"count": n, "games": [{game_id, home, away, start_time, updated_at,
  periods: {"ft": {bookmaker: {moneyline: {home, away}, spread: {line, home, away}, total: {line, over, under},
  team_total_*: ..., captured_at?}}}}]}  with decimal prices.
ASSUMPTION (checked by scripts/hoops_compare.py against The Odds API): spread 'line' is the HOME handicap, so the away
point is its negative. Team totals are not stored."""
from __future__ import annotations

import datetime as dt


def parse_time(s) -> dt.datetime | None:
    if not s:
        return None
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def _price(x):
    try:
        p = float(x)
    except (TypeError, ValueError):
        return None
    return p if p > 1.0 else None


def parse_games(body: dict) -> tuple[list[dict], list[dict], int]:
    """Returns (games, lines, skipped). A line is one price on one side of one market at one book."""
    games, lines, skipped = [], [], 0
    for g in (body or {}).get("games", []) or []:
        start, gid = parse_time(g.get("start_time")), g.get("game_id")
        if gid is None or start is None or not g.get("home") or not g.get("away"):
            skipped += 1
            continue
        gid = str(gid)
        games.append({"game_id": gid, "start_time": start, "home_team": g["home"], "away_team": g["away"]})
        for bk, mk in ((g.get("periods") or {}).get("ft") or {}).items():
            if not isinstance(mk, dict):
                continue
            cap = parse_time(mk.get("captured_at"))
            for market, sides in (("moneyline", ("home", "away")), ("spread", ("home", "away")), ("total", ("over", "under"))):
                m = mk.get(market)
                if not isinstance(m, dict):
                    continue
                point = None
                if market != "moneyline":
                    try:
                        point = float(m["line"])
                    except (KeyError, TypeError, ValueError):
                        skipped += 1
                        continue
                for side in sides:
                    p = _price(m.get(side))
                    if p is None:
                        skipped += 1
                        continue
                    pt = point if market != "spread" else (point if side == "home" else -point)
                    lines.append({"game_id": gid, "bookmaker": bk, "market": market, "side": side, "point": pt,
                                  "price_decimal": p, "captured_at": cap})
    return games, lines, skipped


def drop_started(games: list[dict], lines: list[dict], now: dt.datetime) -> tuple[list[dict], list[dict], int]:
    """Games that have started carry in-play prices: never stored."""
    live = {g["game_id"] for g in games if g["start_time"] <= now}
    return ([g for g in games if g["game_id"] not in live], [x for x in lines if x["game_id"] not in live],
            sum(1 for x in lines if x["game_id"] in live))
