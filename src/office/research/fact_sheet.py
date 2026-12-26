"""Fact sheet builder: PURE (no database, no network, no LLM). One sheet = everything the research agents may know about
a game, with every number traceable to a dotted key (see flatten). Agents may only cite keys that exist here.

Honest about what it lacks: no injuries, lineups, player data or news (option A), and no 2026-27 results history yet.
The line-movement flag is a 'the market changed its mind' signal, never labelled as an injury."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from zoneinfo import ZoneInfo

from office.betting import oa_close
from office.betting.clv import devig_two_way

ET = ZoneInfo("America/New_York")
VERSION = 1
BLIND_SPOTS = ["injuries and who is actually playing", "lineups and minutes", "player stats and matchups",
               "news, trades and travel beyond days of rest", "results-based team strength (no 2026-27 history yet)"]
LEVELS = {"none": 0, "small": 1, "big": 2}


def _r(x, n=4):
    return None if x is None else round(float(x), n)


def _best(lines: list[dict], side: str) -> tuple[float | None, str | None]:
    best = (None, None)
    for x in lines:
        if x["market"] == "moneyline" and x["side"] == side and (best[0] is None or x["price_decimal"] > best[0]):
            best = (float(x["price_decimal"]), x["bookmaker"])
    return best


def market_block(lines: list[dict], books: list[str], min_books: int) -> dict:
    out: dict = {}
    ml = oa_close.reference(lines, "moneyline", books, min_books)
    if ml:
        bh, bkh = _best(lines, "home")
        ba, bka = _best(lines, "away")
        out["moneyline"] = {"p_home": _r(ml["p"]["home"]), "p_away": _r(ml["p"]["away"]), "n_books": ml["n_books"],
                            "best_home_price": _r(bh, 3), "best_home_book": bkh,
                            "best_away_price": _r(ba, 3), "best_away_book": bka}
    per_book: dict[str, dict] = {}
    for x in lines:
        if x["market"] == "moneyline":
            per_book.setdefault(x["bookmaker"], {})[x["side"]] = _r(x["price_decimal"], 3)
    if per_book:
        out["books_moneyline"] = per_book
    sp = oa_close.reference(lines, "spread", books, min_books)
    if sp:
        pts = [x["point"] for x in lines if x["market"] == "spread" and x["side"] == "home" and x["point"] is not None]
        out["spread"] = {"home_line": sp["line"]["home"], "p_home_cover": _r(sp["p"]["home"]), "n_books": sp["n_books"],
                         "line_min": min(pts), "line_max": max(pts)}
    tt = oa_close.reference(lines, "total", books, min_books)
    if tt:
        pts = [x["point"] for x in lines if x["market"] == "total" and x["side"] == "over" and x["point"] is not None]
        out["total"] = {"line": tt["line"]["over"], "p_over": _r(tt["p"]["over"]), "n_books": tt["n_books"],
                        "line_min": min(pts), "line_max": max(pts)}
    if sp:
        d = {"margin_home": -sp["line"]["home"]}            # home handicap +4.5 means the market expects home to lose by 4.5
        if tt:
            d["implied_home_points"] = _r((tt["line"]["over"] + d["margin_home"]) / 2, 2)
            d["implied_away_points"] = _r((tt["line"]["over"] - d["margin_home"]) / 2, 2)
        out["derived"] = d
    return out


def movement_block(cur: dict, base: dict | None, base_info: dict | None, cfg: dict) -> dict:
    """cur/base are market blocks. Positive margin_home_change = the market moved toward the home team."""
    if not base or not base_info or not cur:
        return {"available": False, "flag": "unknown", "reason": "first price on file for this game: no earlier price to compare"}
    out: dict = {"available": True, "from_kind": base_info["kind"], "from_snapshot_id": base_info["snapshot_id"],
                 "minutes_between": _r(base_info["minutes_between"], 1)}
    comps: dict[str, float] = {}
    if "moneyline" in cur and "moneyline" in base:
        out["p_home_change_pp"] = _r((cur["moneyline"]["p_home"] - base["moneyline"]["p_home"]) * 100, 2)
        comps["moneyline_pp"] = abs(out["p_home_change_pp"])
    if "derived" in cur and "derived" in base:
        out["margin_home_change"] = _r(cur["derived"]["margin_home"] - base["derived"]["margin_home"], 2)
        comps["margin_pts"] = abs(out["margin_home_change"])
    if "total" in cur and "total" in base:
        out["total_change"] = _r(cur["total"]["line"] - base["total"]["line"], 2)
        comps["total_pts"] = abs(out["total_change"])
    level, why = "none", []
    for name, val in comps.items():
        for lv in ("big", "small"):
            if val >= cfg["movement"][lv][name]:
                if LEVELS[lv] > LEVELS[level]:
                    level = lv
                why.append(f"{name} {val:g} ({lv})")
                break
    out["flag"] = level
    toward = None
    if "margin_home_change" in out and out["margin_home_change"] != 0:
        toward = "home" if out["margin_home_change"] > 0 else "away"
    elif "p_home_change_pp" in out and out["p_home_change_pp"] != 0:
        toward = "home" if out["p_home_change_pp"] > 0 else "away"
    out["toward"] = toward
    out["reason"] = ("market moved" + (f" toward {toward}" if toward else "") + ": " + "; ".join(why)) if why else "no material move"
    return out


def rest_days(tip: dt.datetime, prev_tip: dt.datetime | None) -> int | None:
    """Full days off between games by Eastern date; 0 = back-to-back (same convention as the Mendeley dataset's 0)."""
    if prev_tip is None:
        return None
    return max(0, (tip.astimezone(ET).date() - prev_tip.astimezone(ET).date()).days - 1)


def schedule_block(tip: dt.datetime, home_prev: dt.datetime | None, away_prev: dt.datetime | None, known_since: str) -> dict:
    hr, ar = rest_days(tip, home_prev), rest_days(tip, away_prev)
    out: dict = {"known_since": known_since}
    if hr is not None:
        out["home_rest_days"], out["home_back_to_back"] = hr, hr == 0
    if ar is not None:
        out["away_rest_days"], out["away_back_to_back"] = ar, ar == 0
    if hr is not None and ar is not None:
        out["rest_edge_home"] = hr - ar
    return out


def second_feed_block(hoops_lines: list[dict] | None, hoops_start: dt.datetime | None, consensus_p_home: float | None) -> dict:
    if not hoops_lines:
        return {}
    out: dict = {"books": len({x["bookmaker"] for x in hoops_lines})}
    if hoops_start:
        out["actual_start_utc"] = hoops_start.astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%MZ")
    pin = {x["side"]: x["price_decimal"] for x in hoops_lines if x["bookmaker"] == "pinnacle" and x["market"] == "moneyline"}
    if "home" in pin and "away" in pin:
        p_home, _ = devig_two_way(float(pin["home"]), float(pin["away"]))
        out["pinnacle_p_home"] = _r(p_home)
        if consensus_p_home is not None:
            out["pinnacle_minus_consensus_pp"] = _r((p_home - consensus_p_home) * 100, 2)
    return out


def build(*, event: dict, lines: list[dict], snapshot: dict, baseline: dict | None, hoops: dict | None,
          prev_tips: dict, cfg: dict, consensus_books: list[str], min_books: int) -> dict:
    """event: event_id, home_team, away_team, commence_time. snapshot: snapshot_id, kind, fetched_at.
    baseline: {snapshot_id, kind, fetched_at, lines} or None. hoops: {lines, start_time} or None.
    prev_tips: {'home': datetime|None, 'away': datetime|None}."""
    tip, as_of = event["commence_time"], snapshot["fetched_at"]
    market = market_block(lines, consensus_books, min_books)
    base_market, base_info = None, None
    if baseline and baseline["snapshot_id"] != snapshot["snapshot_id"]:
        base_market = market_block(baseline["lines"], consensus_books, min_books)
        base_info = {"kind": baseline["kind"], "snapshot_id": baseline["snapshot_id"],
                     "minutes_between": (as_of - baseline["fetched_at"]).total_seconds() / 60}
    movement = movement_block(market, base_market, base_info, cfg)
    p_home = market.get("moneyline", {}).get("p_home")
    sheet = {
        "version": VERSION,
        "game": {"event_id": event["event_id"], "home": event["home_team"], "away": event["away_team"],
                 "tip_utc": tip.astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%MZ"),
                 "tip_et": tip.astimezone(ET).strftime("%Y-%m-%d %H:%M ET")},
        "as_of": {"snapshot_id": snapshot["snapshot_id"], "kind": snapshot["kind"],
                  "minutes_to_tip": _r((tip - as_of).total_seconds() / 60, 1)},
        "market": market,
        "movement": movement,
        "schedule": schedule_block(tip, prev_tips.get("home"), prev_tips.get("away"), cfg["schedule_known_since"]),
        "second_feed": second_feed_block(hoops["lines"] if hoops else None, hoops["start_time"] if hoops else None, p_home),
        "limits": {"max_delta": cfg["max_delta"]},
    }
    quality = []
    if "moneyline" not in market:
        quality.append("no moneyline consensus: too few books quote both sides")
    elif market["moneyline"]["n_books"] < cfg["min_books_warn"]:
        quality.append(f"moneyline consensus rests on only {market['moneyline']['n_books']} books")
    for m in ("spread", "total"):
        if m not in market:
            quality.append(f"no {m} consensus")
    if "pinnacle_p_home" not in sheet["second_feed"]:
        quality.append("no Pinnacle price for this game")
    if movement["flag"] == "unknown":
        quality.append("no earlier price: movement unknown")
    if "home_rest_days" not in sheet["schedule"] or "away_rest_days" not in sheet["schedule"]:
        quality.append("rest days unknown for at least one team (no earlier game on file)")
    sheet["data_quality"] = quality
    sheet["blind_spots"] = BLIND_SPOTS
    return sheet


def flatten(sheet: dict, prefix: str = "") -> dict:
    """{'market.moneyline.p_home': 0.512, ...}: the only keys an agent may cite. Lists and None are left out."""
    out: dict = {}
    for k, v in sheet.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(flatten(v, key + "."))
        elif isinstance(v, (int, float, str, bool)):
            out[key] = v
    return out


def sheet_hash(sheet: dict) -> str:
    return hashlib.sha256(json.dumps(sheet, sort_keys=True, default=str).encode()).hexdigest()[:16]


def render(sheet: dict) -> str:
    """Short human-readable view for the terminal."""
    g, a, m, mv, s, f = (sheet[k] for k in ("game", "as_of", "market", "movement", "schedule", "second_feed"))
    L = [f"{g['away']} @ {g['home']}   tip {g['tip_et']}  ({a['minutes_to_tip']:g} min after the snapshot: {a['kind']} #{a['snapshot_id']})"]
    if "moneyline" in m:
        x = m["moneyline"]
        L.append(f"  moneyline fair P(home) {x['p_home']:.3f} / P(away) {x['p_away']:.3f}  [{x['n_books']} books]  best home {x['best_home_price']} @ {x['best_home_book']}, best away {x['best_away_price']} @ {x['best_away_book']}")
    if "spread" in m:
        x = m["spread"]
        L.append(f"  spread home {x['home_line']:+g}  P(home covers) {x['p_home_cover']:.3f}  [{x['n_books']} books, lines {x['line_min']:+g}..{x['line_max']:+g}]")
    if "total" in m:
        x = m["total"]
        L.append(f"  total {x['line']:g}  P(over) {x['p_over']:.3f}  [{x['n_books']} books, lines {x['line_min']:g}..{x['line_max']:g}]")
    if "derived" in m and "implied_home_points" in m["derived"]:
        d = m["derived"]
        L.append(f"  market-implied score: home {d['implied_home_points']:g}, away {d['implied_away_points']:g}  (margin {d['margin_home']:+g} for home)")
    L.append(f"  movement: {mv['flag'].upper()}  {mv['reason']}" + (f"  [vs {mv['from_kind']} #{mv['from_snapshot_id']}, {mv['minutes_between']:g} min earlier]" if mv.get("available") else ""))
    if mv.get("available"):
        L.append("    " + ", ".join(f"{k} {mv[k]:+g}" for k in ("p_home_change_pp", "margin_home_change", "total_change") if k in mv))
    if "home_rest_days" in s or "away_rest_days" in s:
        L.append(f"  rest days: home {s.get('home_rest_days', '?')}, away {s.get('away_rest_days', '?')}")
    else:
        L.append(f"  rest days: unknown (our schedule starts {s['known_since']})")
    if f:
        L.append("  second feed: " + ", ".join(f"{k}={v}" for k, v in f.items()))
    L.append("  quality: " + ("; ".join(sheet["data_quality"]) if sheet["data_quality"] else "no warnings"))
    return "\n".join(L)
