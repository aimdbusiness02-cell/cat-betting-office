"""Pure parsing of The Odds API payloads (no network, no database)."""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
MARKET = {"h2h": "moneyline", "spreads": "spread", "totals": "total"}


def parse_time(s: str | None) -> dt.datetime | None:
    if not s:
        return None
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def game_date_et(commence: dt.datetime) -> dt.date:
    """The calendar date of the game in US Eastern time (NBA 'game day')."""
    return commence.astimezone(ET).date()


def game_ref(home: str, away: str, commence: dt.datetime) -> str:
    return f"{game_date_et(commence).isoformat()}|{home}|{away}"


def parse_events(body: list) -> list[dict]:
    out = []
    for e in body:
        t = parse_time(e.get("commence_time"))
        if not (e.get("id") and e.get("home_team") and e.get("away_team") and t):
            continue
        out.append({"event_id": e["id"], "commence_time": t, "home_team": e["home_team"], "away_team": e["away_team"]})
    return out


def parse_scores(body: list) -> list[dict]:
    """Only COMPLETED games with two whole-number scores that match the home/away names are returned."""
    out = []
    for e in body:
        if not e.get("completed") or not e.get("scores"):
            continue
        by = {s["name"]: s["score"] for s in e["scores"]}
        try:
            hs, as_ = int(by[e["home_team"]]), int(by[e["away_team"]])
        except (KeyError, ValueError, TypeError):
            continue
        t = parse_time(e.get("commence_time"))
        if t is None or hs == as_ or hs < 0 or as_ < 0:
            continue
        out.append({"event_id": e["id"], "commence_time": t, "home_team": e["home_team"],
                    "away_team": e["away_team"], "home_score": hs, "away_score": as_})
    return out


def parse_odds(body: list) -> tuple[list[dict], list[dict], int]:
    """Returns (events, lines, skipped). A line is one price on one side of one market at one book.
    Outcomes that cannot be matched to home/away/over/under, or with a price <= 1, are skipped and counted."""
    events = parse_events(body)
    lines, skipped = [], 0
    for e in body:
        home, away = e.get("home_team"), e.get("away_team")
        for b in e.get("bookmakers", []):
            upd = parse_time(b.get("last_update"))
            for m in b.get("markets", []):
                market = MARKET.get(m.get("key"))
                if market is None:
                    skipped += len(m.get("outcomes", []))
                    continue
                for o in m.get("outcomes", []):
                    name, price = o.get("name"), o.get("price")
                    side = ("home" if name == home else "away" if name == away else
                            "over" if name == "Over" else "under" if name == "Under" else None)
                    if (market == "total") != (side in ("over", "under")) or side is None:
                        skipped += 1
                        continue
                    try:
                        price = float(price)
                    except (TypeError, ValueError):
                        skipped += 1
                        continue
                    if price <= 1.0 or (market != "moneyline" and o.get("point") is None):
                        skipped += 1
                        continue
                    lines.append({"event_id": e["id"], "bookmaker": b["key"], "market": market, "side": side,
                                  "point": None if market == "moneyline" else float(o["point"]),
                                  "price_decimal": price, "book_last_update": upd})
    return events, lines, skipped


def drop_started(events: list[dict], lines: list[dict], now: dt.datetime) -> tuple[list[dict], list[dict], int]:
    """Removes games that have already started: their prices are in-play prices and must never be stored as pre-game
    odds. Returns (events, lines, number of lines dropped)."""
    live = {e["event_id"] for e in events if e["commence_time"] <= now}
    keep_e = [e for e in events if e["event_id"] not in live]
    keep_l = [x for x in lines if x["event_id"] not in live]
    return keep_e, keep_l, len(lines) - len(keep_l)
