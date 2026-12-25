"""Line shopper: a PRICE bettor, not a predictor. Pure builder plus a small database runner.

For each moneyline, the fair probability is the de-vigged average of the consensus books (the same method as the
closing reference). The shopper looks for the best price on either side among the shopping books and bets only if
that price beats the fair probability by min_edge. It claims no knowledge about the game: any edge it records is a
price difference between books, measured afterwards by closing-line value against the consensus close.

Cautions (also in docs/BETTING.md): a big gap is more often a stale or erroneous price than a gift, so gaps above
max_edge are skipped; a real account at each book, its limits and its rules are not modelled here."""
from __future__ import annotations

import datetime as dt

from office.betting import oa_close, recorder
from office.sports.nba import oa_parse


def best_prices(lines: list[dict], books: list[str]) -> dict[str, tuple[float, str]]:
    """{'home': (price, book), 'away': (price, book)} among the shopping books (moneyline). Missing side = absent."""
    best: dict[str, tuple[float, str]] = {}
    for x in lines:
        if x["market"] != "moneyline" or x["bookmaker"] not in books or x["side"] not in ("home", "away"):
            continue
        p = float(x["price_decimal"])
        if p > 1.0 and (x["side"] not in best or p > best[x["side"]][0]):
            best[x["side"]] = (p, x["bookmaker"])
    return best


def build_bet(event: dict, lines: list[dict], snapshot_at: dt.datetime, scfg: dict, consensus_books: list[str],
              min_books: int) -> dict | None:
    """None when there is no consensus, no price, or no edge inside [min_edge, max_edge]."""
    ref = oa_close.reference(lines, "moneyline", consensus_books, min_books)
    if ref is None:
        return None
    best = best_prices(lines, scfg["shopping_books"])
    cands = []
    for side, (price, book) in best.items():
        edge = price * ref["p"][side] - 1.0
        cands.append((edge, side, price, book))
    if not cands:
        return None
    edge, side, price, book = max(cands)
    if edge < float(scfg["min_edge"]) or edge > float(scfg["max_edge"]):
        return None
    p = ref["p"][side]
    return {"game_date": oa_parse.game_date_et(event["commence_time"]), "home_team": event["home_team"],
            "away_team": event["away_team"], "tip_time": event["commence_time"], "market": "moneyline", "side": side,
            "line": None, "decimal_odds": price, "p_win": p, "p_lose": 1.0 - p,
            "model_id": scfg["model_id"], "agent": scfg["agent"], "event_id": event["event_id"],
            "odds_source": f"theoddsapi:{book}", "odds_snapshot_at": snapshot_at,
            "reasoning": (f"price only, no view on the game: best price {price:.3f} at {book} vs fair p {p:.3f} from "
                          f"{ref['n_books']} books = {edge:+.1%} expected return at the consensus price")}


def run(conn, now: dt.datetime, scfg: dict, settle_cfg: dict, rules, starting_bankroll: float) -> dict:
    """Places shopper bets from the newest snapshot if it is fresh. Stakes use quarter-Kelly with the caps."""
    if not scfg.get("enabled"):
        return {"placed": 0, "skipped": "disabled"}
    snap = conn.execute("select snapshot_id, fetched_at from oa_snapshots where fetched_at >= %s order by fetched_at desc limit 1",
                        (now - dt.timedelta(minutes=scfg["max_snapshot_age_minutes"]),)).fetchone()
    if snap is None:
        return {"placed": 0, "skipped": "no fresh snapshot"}
    recorder.ensure_started(conn, starting_bankroll, now)
    earliest = now + dt.timedelta(minutes=scfg["min_minutes_to_tip"])
    events = conn.execute(
        "select e.event_id, e.commence_time, e.home_team, e.away_team from oa_events e where e.commence_time >= %s"
        " and exists (select 1 from oa_lines l where l.snapshot_id=%s and l.event_id=e.event_id) order by e.commence_time",
        (earliest, snap[0])).fetchall()
    placed, reasons = 0, {}
    for ev in events:
        event = {"event_id": ev[0], "commence_time": ev[1], "home_team": ev[2], "away_team": ev[3]}
        rows = conn.execute("select bookmaker, market, side, point, price_decimal from oa_lines where snapshot_id=%s and event_id=%s",
                            (snap[0], ev[0])).fetchall()
        lines = [{"bookmaker": r[0], "market": r[1], "side": r[2], "point": None if r[3] is None else float(r[3]),
                  "price_decimal": float(r[4])} for r in rows]
        bet = build_bet(event, lines, snap[1], scfg, settle_cfg["consensus_books"], settle_cfg["min_books"])
        if bet is None:
            reasons["no edge in range"] = reasons.get("no edge in range", 0) + 1
            continue
        r = recorder.place_bet(conn, now=now, bet=bet, rules=rules)
        if r["placed"]:
            placed += 1
        else:
            reasons[r["reason"]] = reasons.get(r["reason"], 0) + 1
    return {"placed": placed, "skipped": reasons}
