"""bettor_sides: the only bettor that uses a VIEW. It acts only on a desk meeting that ended 'approved'.

The meeting turns the market's fair probability into p_final (a shift of at most 3 pp that survived the Skeptic). This
bettor takes the best moneyline price among the shopping books for the side p_final favours, and bets only if
price * p_final - 1 is inside [min_edge, max_edge]. With a zero shift almost nothing passes (the books' margin), which
is the honest expectation. Prices come from the snapshot the meeting was based on, and only while it is still fresh."""
from __future__ import annotations

import datetime as dt

from office.betting import recorder, risk
from office.betting.shopper import best_prices
from office.sports.nba import oa_parse


def build_bet(event: dict, lines: list[dict], snapshot_at: dt.datetime, scfg: dict, meeting: dict) -> dict | None:
    p_home = meeting["p_final_home"]
    if p_home is None or not 0.0 < p_home < 1.0:
        return None
    best = best_prices(lines, scfg["shopping_books"])
    cands = []
    for side, (price, book) in best.items():
        p = p_home if side == "home" else 1.0 - p_home
        cands.append((price * p - 1.0, side, price, book, p))
    if not cands:
        return None
    edge, side, price, book, p = max(cands)
    if edge < float(scfg["min_edge"]) or edge > float(scfg["max_edge"]):
        return None
    pm = meeting["p_market_home"]
    pm_side = None if pm is None else (pm if side == "home" else 1.0 - pm)
    return {"game_date": oa_parse.game_date_et(event["commence_time"]), "home_team": event["home_team"],
            "away_team": event["away_team"], "tip_time": event["commence_time"], "market": "moneyline", "side": side,
            "line": None, "decimal_odds": price, "p_win": p, "p_lose": 1.0 - p,
            "p_lo": pm_side, "p_hi": p, "model_id": scfg["model_id"], "agent": scfg["agent"], "event_id": event["event_id"],
            "odds_source": f"theoddsapi:{book}", "odds_snapshot_at": snapshot_at,
            "reasoning": (f"approved desk shift of {meeting['delta_home_pp']:+g} pp to the home probability "
                          f"(market {pm:.3f} -> {p_home:.3f}); best price {price:.3f} at {book} = {edge:+.1%} expected return "
                          f"at the shifted probability. Meeting #{meeting['meeting_id']}: {meeting['summary']}")}


def run(conn, now: dt.datetime, scfg: dict, settle_cfg: dict, rules, starting_bankroll: float,
        risk_cfg: dict | None = None) -> dict:
    if not scfg.get("enabled"):
        return {"placed": 0, "skipped": "disabled"}
    recorder.ensure_started(conn, starting_bankroll, now)
    earliest = now + dt.timedelta(minutes=scfg["min_minutes_to_tip"])
    rows = conn.execute(
        "select distinct on (m.event_id) m.meeting_id, m.event_id, m.snapshot_id, m.p_market_home, m.p_final_home,"
        " m.delta_home_pp, m.summary, s.fetched_at, e.commence_time, e.home_team, e.away_team"
        " from meetings m join oa_events e on e.event_id=m.event_id join oa_snapshots s on s.snapshot_id=m.snapshot_id"
        " where m.outcome='approved' and m.finished_at >= %s and e.commence_time >= %s"
        " order by m.event_id, m.started_at desc",
        (now - dt.timedelta(hours=scfg["max_meeting_age_hours"]), earliest)).fetchall()
    placed, reasons = 0, {}
    for (mid, eid, sid, pm, pf, dl, summ, snap_at, tip, home, away) in rows:
        if now - snap_at > dt.timedelta(minutes=scfg["max_snapshot_age_minutes"]):
            reasons["prices too old"] = reasons.get("prices too old", 0) + 1
            continue
        lrows = conn.execute("select bookmaker, market, side, point, price_decimal from oa_lines where snapshot_id=%s and event_id=%s",
                             (sid, eid)).fetchall()
        lines = [{"bookmaker": r[0], "market": r[1], "side": r[2], "point": None if r[3] is None else float(r[3]),
                  "price_decimal": float(r[4])} for r in lrows]
        meeting = {"meeting_id": mid, "p_market_home": None if pm is None else float(pm),
                   "p_final_home": None if pf is None else float(pf), "delta_home_pp": float(dl or 0), "summary": summ or ""}
        bet = build_bet({"event_id": eid, "commence_time": tip, "home_team": home, "away_team": away}, lines, snap_at, scfg, meeting)
        if bet is None:
            reasons["no edge at the shifted probability"] = reasons.get("no edge at the shifted probability", 0) + 1
            continue
        r = risk.place_with_risk(conn, now=now, bet=bet, rules=rules, cfg=risk_cfg)
        if r["placed"]:
            placed += 1
        else:
            reasons[r["reason"]] = reasons.get(r["reason"], 0) + 1
    return {"placed": placed, "skipped": reasons}
