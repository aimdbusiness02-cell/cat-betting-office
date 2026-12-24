"""Database glue: closing values and grading, driven by The Odds API data. No provider calls, so it costs no credits.
Safe to run every tick: both steps only touch bets that still need them. Does not commit (caller's transaction)."""
from __future__ import annotations

import datetime as dt

from office.betting import oa_close, recorder


def _lines_for(conn, snapshot_id: int, event_id: str) -> list[dict]:
    rows = conn.execute("select bookmaker, market, side, point, price_decimal from oa_lines"
                        " where snapshot_id=%s and event_id=%s", (snapshot_id, event_id)).fetchall()
    return [{"bookmaker": r[0], "market": r[1], "side": r[2], "point": None if r[3] is None else float(r[3]),
             "price_decimal": float(r[4])} for r in rows]


def record_closes(conn, now: dt.datetime, cfg: dict) -> dict:
    """For bets whose game has started and that have no closing value yet: use the last snapshot taken before tip-off,
    but only if it is at most max_close_age_minutes old at tip. Otherwise record why there is no CLV."""
    books, min_books = cfg["consensus_books"], cfg["min_books"]
    max_age = dt.timedelta(minutes=cfg["max_close_age_minutes"])
    events = conn.execute("select distinct event_id, tip_time from bets where event_id is not null and tip_time <= %s"
                          " and closing_snapshot_at is null and clv_note is null", (now,)).fetchall()
    done = no_snap = few = 0
    for event_id, tip in events:
        snap = conn.execute(
            "select s.snapshot_id, s.fetched_at from oa_snapshots s where s.fetched_at < %s and s.fetched_at >= %s"
            " and exists (select 1 from oa_lines l where l.snapshot_id=s.snapshot_id and l.event_id=%s)"
            " order by s.fetched_at desc limit 1", (tip, tip - max_age, event_id)).fetchone()
        if snap is None:
            conn.execute("update bets set clv_note='no snapshot within the closing window' where event_id=%s"
                         " and closing_snapshot_at is null and clv_note is null", (event_id,))
            no_snap += 1
            continue
        lines = _lines_for(conn, snap[0], event_id)
        for game_ref, market in conn.execute("select distinct game_ref, market from bets where event_id=%s", (event_id,)).fetchall():
            ref = oa_close.reference(lines, market, books, min_books)
            if ref is None:
                conn.execute("update bets set clv_note='too few books quoted this market at the close', closing_snapshot_at=%s"
                             " where event_id=%s and market=%s and closing_snapshot_at is null", (snap[1], event_id, market))
                few += 1
                continue
            recorder.record_close(conn, game_ref=game_ref, market=market, close_line=ref["line"],
                                  close_odds={side: 1.0 / p for side, p in ref["p"].items()}, snapshot_at=snap[1])
            done += 1
    return {"closed": done, "no_snapshot": no_snap, "too_few_books": few}


def grade_finished(conn, now: dt.datetime) -> int:
    """Grades every open bet whose event is completed with a final score."""
    rows = conn.execute(
        "select distinct b.game_ref, e.home_score, e.away_score from bets b join oa_events e on e.event_id=b.event_id"
        " where b.status='open' and e.completed and e.home_score is not null and e.away_score is not null").fetchall()
    n = 0
    for game_ref, hs, as_ in rows:
        n += recorder.grade_game(conn, game_ref=game_ref, home_score=int(hs), away_score=int(as_), final=True, now=now)
    return n
