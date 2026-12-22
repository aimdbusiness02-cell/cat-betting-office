"""Pure parser: TheRundown v2 events JSON -> event rows + odds line rows. No I/O.

Structure (verified on saved real responses, 2026-12-20):
  event.teams[] has is_home/is_away and a provider team_id
  event.markets[] -> market_id (1 moneyline, 2 handicap/spread, 3 totals), period_id (0 = full game)
    .participants[] -> TYPE_TEAM (id = provider team id) for 1,2; TYPE_RESULT named Over/Under for 3
      .lines[] -> value (str or null), prices{affiliate_id: {price (American), is_main_line, updated_at}}
"""
from __future__ import annotations

MARKETS = {1: "h2h", 2: "spreads", 3: "totals"}


def american_to_decimal(price: int) -> float:
    """American odds -> decimal odds. +125 -> 2.25, -110 -> 1.9091. |price| must be >= 100."""
    if price >= 100:
        return round(1 + price / 100, 4)
    if price <= -100:
        return round(1 + 100 / abs(price), 4)
    raise ValueError(f"invalid American price {price}")


def match_team(mascot: str, teams: list[tuple[str, str]]) -> str | None:
    """Match by trailing words of our full team name (e.g. 'Nets' != 'Hornets'). None if not unique."""
    # TheRundown writes "Trailblazers" (one word); the NBA writes "Trail Blazers".
    m = (mascot or "").lower().replace("trailblazers", "trail blazers").split()
    if not m:
        return None
    hits = [tid for tid, name in teams if name.lower().split()[-len(m):] == m]
    return hits[0] if len(hits) == 1 else None


def _side(market: str, p: dict, home_rid, away_rid) -> str | None:
    if market == "totals":
        n = (p.get("name") or "").strip().lower()
        return n if n in ("over", "under") else None
    if p.get("id") == home_rid:
        return "home"
    if p.get("id") == away_rid:
        return "away"
    return None


def parse_events(events: list[dict], teams: list[tuple[str, str]], affiliates: dict[int, str]):
    """Returns (event_rows, line_rows, problems, stats). Never guesses: bad data goes to problems."""
    ev_rows, lines, problems = [], [], []
    stats = {"events": 0, "events_with_markets": 0, "prices_seen": 0, "prices_kept": 0,
             "non_main_skipped": 0}
    for ev in events:
        stats["events"] += 1
        eid = ev["event_id"]
        home = next((t for t in ev.get("teams", []) if t.get("is_home")), None)
        away = next((t for t in ev.get("teams", []) if t.get("is_away")), None)
        if not home or not away:
            problems.append(f"{eid}: cannot identify home/away team")
            continue
        hid, aid = match_team(home.get("mascot"), teams), match_team(away.get("mascot"), teams)
        if hid is None or aid is None:
            problems.append(f"{eid}: team not matched ({away.get('name')} {away.get('mascot')} @ "
                            f"{home.get('name')} {home.get('mascot')})")
        ev_rows.append({
            "provider_event_id": eid, "event_date_utc": ev.get("event_date"),
            "status": (ev.get("score") or {}).get("event_status"),
            "home_team_id": hid, "away_team_id": aid,
            "home_name": f"{home.get('name')} {home.get('mascot')}".strip(),
            "away_name": f"{away.get('name')} {away.get('mascot')}".strip(),
        })
        markets = ev.get("markets") or []
        if markets:
            stats["events_with_markets"] += 1
        seen = set()
        for m in markets:
            market = MARKETS.get(m.get("market_id"))
            if market is None or m.get("period_id") != 0:
                continue
            for p in m.get("participants", []):
                side = _side(market, p, home["team_id"], away["team_id"])
                if side is None:
                    problems.append(f"{eid}: unknown participant {p.get('name')!r} in {market}")
                    continue
                for ln in p.get("lines", []):
                    try:
                        line = None if ln.get("value") in (None, "") else float(ln["value"])
                    except ValueError:
                        problems.append(f"{eid}: bad line value {ln.get('value')!r}")
                        continue
                    for aff, pr in (ln.get("prices") or {}).items():
                        stats["prices_seen"] += 1
                        if not pr.get("is_main_line"):
                            stats["non_main_skipped"] += 1
                            continue
                        try:
                            price = int(pr["price"])
                            dec = american_to_decimal(price)
                        except (KeyError, TypeError, ValueError):
                            problems.append(f"{eid}: bad price {pr.get('price')!r} book {aff}")
                            continue
                        book = affiliates.get(int(aff)) or f"rundown_{aff}"
                        key = (book, market, side)
                        if key in seen:
                            problems.append(f"{eid}: duplicate main line {key}")
                            continue
                        seen.add(key)
                        stats["prices_kept"] += 1
                        lines.append({"provider_event_id": eid, "book": book, "market": market,
                                      "side": side, "line": line, "price_american": price,
                                      "price_decimal": dec, "provider_last_update": pr.get("updated_at")})
    return ev_rows, lines, problems, stats
