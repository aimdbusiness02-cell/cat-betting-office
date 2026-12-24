"""Database writes for The Odds API data. Does not commit: the caller commits."""
from __future__ import annotations

import datetime as dt

from office.sports.nba import oa_parse


def upsert_events(conn, events: list[dict], now: dt.datetime) -> int:
    for e in events:
        conn.execute(
            "insert into oa_events(event_id, commence_time, home_team, away_team, first_seen_at, last_seen_at)"
            " values (%s,%s,%s,%s,%s,%s) on conflict (event_id) do update set commence_time=excluded.commence_time,"
            " last_seen_at=excluded.last_seen_at",
            (e["event_id"], e["commence_time"], e["home_team"], e["away_team"], now, now))
    return len(events)


def save_snapshot(conn, *, body: list, kind: str, markets: str, usage: dict, now: dt.datetime) -> dict:
    events, lines, skipped = oa_parse.parse_odds(body)
    events, lines, inplay = oa_parse.drop_started(events, lines, now)      # never store in-play prices
    upsert_events(conn, events, now)
    sid = conn.execute(
        "insert into oa_snapshots(fetched_at, kind, markets, credits_cost, credits_remaining, n_events, n_lines)"
        " values (%s,%s,%s,%s,%s,%s,%s) returning snapshot_id",
        (now, kind, markets, usage.get("cost"), usage.get("remaining"), len(events), len(lines))).fetchone()[0]
    for ln in lines:
        conn.execute(
            "insert into oa_lines(snapshot_id, event_id, bookmaker, market, side, point, price_decimal, book_last_update)"
            " values (%s,%s,%s,%s,%s,%s,%s,%s) on conflict do nothing",
            (sid, ln["event_id"], ln["bookmaker"], ln["market"], ln["side"], ln["point"], ln["price_decimal"],
             ln["book_last_update"]))
    return {"snapshot_id": sid, "events": len(events), "lines": len(lines), "skipped": skipped, "inplay_dropped": inplay}


def apply_scores(conn, body: list, now: dt.datetime) -> int:
    """Marks events completed with their final scores. Returns how many events changed."""
    n = 0
    for s in oa_parse.parse_scores(body):
        upsert_events(conn, [s], now)
        cur = conn.execute(
            "update oa_events set completed=true, home_score=%s, away_score=%s, scores_fetched_at=%s"
            " where event_id=%s and (completed=false or home_score is distinct from %s or away_score is distinct from %s)",
            (s["home_score"], s["away_score"], now, s["event_id"], s["home_score"], s["away_score"]))
        n += cur.rowcount
    return n
