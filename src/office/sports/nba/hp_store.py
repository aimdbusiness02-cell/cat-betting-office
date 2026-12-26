"""Database writes for HoopsAPI data. Does not commit: the caller commits."""
from __future__ import annotations

import datetime as dt

from office.sports.nba import hp_parse


def save_snapshot(conn, *, body: dict, kind: str, now: dt.datetime) -> dict:
    games, lines, skipped = hp_parse.parse_games(body)
    games, lines, inplay = hp_parse.drop_started(games, lines, now)
    for g in games:
        conn.execute(
            "insert into hp_games(game_id, start_time, home_team, away_team, first_seen_at, last_seen_at)"
            " values (%s,%s,%s,%s,%s,%s) on conflict (game_id) do update set start_time=excluded.start_time,"
            " last_seen_at=excluded.last_seen_at",
            (g["game_id"], g["start_time"], g["home_team"], g["away_team"], now, now))
    sid = conn.execute("insert into hp_snapshots(fetched_at, kind, n_games, n_lines) values (%s,%s,%s,%s) returning snapshot_id",
                       (now, kind, len(games), len(lines))).fetchone()[0]
    for x in lines:
        conn.execute(
            "insert into hp_lines(snapshot_id, game_id, bookmaker, market, side, point, price_decimal, captured_at)"
            " values (%s,%s,%s,%s,%s,%s,%s,%s) on conflict do nothing",
            (sid, x["game_id"], x["bookmaker"], x["market"], x["side"], x["point"], x["price_decimal"], x["captured_at"]))
    books = {x["bookmaker"] for x in lines}
    pin = {x["game_id"] for x in lines if x["bookmaker"] == "pinnacle"}
    return {"snapshot_id": sid, "games": len(games), "lines": len(lines), "books": sorted(books),
            "pinnacle_games": len(pin), "skipped": skipped, "inplay_dropped": inplay}
