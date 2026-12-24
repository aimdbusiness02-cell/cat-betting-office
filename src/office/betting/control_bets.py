"""Control bettor: a pipeline check, not a strategy. Pure builder plus a small database runner."""
from __future__ import annotations

import datetime as dt
import hashlib

from office.betting import oa_close, recorder
from office.sports.nba import oa_parse


def pick_side(event_id: str) -> str:
    """A reproducible coin flip: the same event always gets the same side."""
    return "home" if int(hashlib.sha1(event_id.encode()).hexdigest()[:8], 16) % 2 == 0 else "away"


def build_bet(event: dict, lines: list[dict], snapshot_at: dt.datetime, ccfg: dict, books: list[str],
              min_books: int) -> dict | None:
    """event = {event_id, commence_time, home_team, away_team}. None when the book or the consensus is missing."""
    side = pick_side(event["event_id"])
    ref = oa_close.reference(lines, "moneyline", books, min_books)
    quote = next((x for x in lines if x["bookmaker"] == ccfg["book"] and x["market"] == "moneyline" and x["side"] == side), None)
    if ref is None or quote is None:
        return None
    p = ref["p"][side]
    return {"game_date": oa_parse.game_date_et(event["commence_time"]), "home_team": event["home_team"],
            "away_team": event["away_team"], "tip_time": event["commence_time"], "market": "moneyline", "side": side,
            "line": None, "decimal_odds": quote["price_decimal"], "p_win": p, "p_lose": 1.0 - p,
            "model_id": ccfg["model_id"], "agent": ccfg["agent"], "event_id": event["event_id"],
            "odds_source": f"theoddsapi:{ccfg['book']}", "odds_snapshot_at": snapshot_at,
            "reasoning": f"control: coin-flip side, {ccfg['book']} price, no opinion (fair p from consensus of {ref['n_books']} books)"}


def run(conn, now: dt.datetime, ccfg: dict, settle_cfg: dict, rules, starting_bankroll: float) -> dict:
    """Places control bets from the newest snapshot, if it is fresh. Never touches real agents' bets."""
    if not ccfg.get("enabled"):
        return {"placed": 0, "skipped": "disabled"}
    snap = conn.execute("select snapshot_id, fetched_at from oa_snapshots where fetched_at >= %s order by fetched_at desc limit 1",
                        (now - dt.timedelta(minutes=ccfg["max_snapshot_age_minutes"]),)).fetchone()
    if snap is None:
        return {"placed": 0, "skipped": "no fresh snapshot"}
    recorder.ensure_started(conn, starting_bankroll, now)
    earliest = now + dt.timedelta(minutes=ccfg["min_minutes_to_tip"])
    events = conn.execute(
        "select e.event_id, e.commence_time, e.home_team, e.away_team from oa_events e where e.commence_time >= %s"
        " and exists (select 1 from oa_lines l where l.snapshot_id=%s and l.event_id=e.event_id)", (earliest, snap[0])).fetchall()
    placed, reasons = 0, {}
    for ev in events:
        event = {"event_id": ev[0], "commence_time": ev[1], "home_team": ev[2], "away_team": ev[3]}
        rows = conn.execute("select bookmaker, market, side, point, price_decimal from oa_lines where snapshot_id=%s and event_id=%s",
                            (snap[0], ev[0])).fetchall()
        lines = [{"bookmaker": r[0], "market": r[1], "side": r[2], "point": None if r[3] is None else float(r[3]),
                  "price_decimal": float(r[4])} for r in rows]
        bet = build_bet(event, lines, snap[1], ccfg, settle_cfg["consensus_books"], settle_cfg["min_books"])
        if bet is None:
            reasons["no price or consensus"] = reasons.get("no price or consensus", 0) + 1
            continue
        r = recorder.place_bet(conn, now=now, bet=bet, rules=rules, flat_stake=float(ccfg["flat_stake"]))
        if r["placed"]:
            placed += 1
        else:
            reasons[r["reason"]] = reasons.get(r["reason"], 0) + 1
    return {"placed": placed, "skipped": reasons}
