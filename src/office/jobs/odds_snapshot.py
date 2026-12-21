"""Take one odds snapshot from TheRundown and save it (UTC today + tomorrow).

    python -m office.jobs.odds_snapshot --window adhoc
Windows: morning | pretip | closing | adhoc. pretip/closing run at priority 0 (may use the reserve).
Cost per call is read from the provider header named in limits.yaml (falls back to an estimate).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import time

from office.core.config import books, limits
from office.core.db import connect
from office.core.events import emit
from office.gateway import budget
from office.providers import rundown
from office.sports.nba.odds_parse import parse_events

PROVIDER = "therundown"


def run(window: str, dates: list[dt.date] | None = None) -> int:
    priority = 0 if window in ("pretip", "closing") else 1
    cfg, bk = limits()["odds"][PROVIDER], books()[PROVIDER]
    affiliates = {int(k): v for k, v in bk["affiliates"].items()}
    today = dt.datetime.now(dt.timezone.utc).date()
    days = list(dates) if dates else [today, today + dt.timedelta(days=1)]
    ev_all, lines_all, problems_all, units_total, hdrs, metas = {}, [], [], 0.0, {}, []
    any_estimated = False

    with connect() as conn:
        teams = [(r[0], r[1]) for r in conn.execute("select team_id, name from teams")]
        for i, day in enumerate(days):
            dec = budget.check(conn, PROVIDER, priority=priority)
            if not dec.ok:
                emit(conn, agent="api_budget_officer", department="management", action="deny_call",
                     state="budget_exhausted", message=f"TheRundown {day}: {dec.reason}", severity="warn")
                conn.commit()
                print(f"BUDGET DENIED for {day}: {dec.reason}")
                if i == 0:
                    return 2
                break
            if i:
                time.sleep(1.1)   # provider limit: 1 request/s
            t0 = time.time()
            try:
                body, h = rundown.fetch_events(day, bk["request_affiliate_ids"])
            except rundown.RundownError as e:
                budget.record(conn, PROVIDER, units=0, ok=False, department="stats", priority=priority,
                              http_status=e.status)
                emit(conn, agent="odds_clerk", department="stats", action="fetch_odds", state="waiting_data",
                     message=str(e), severity="error")
                conn.commit()
                print("FETCH FAILED:", e)
                return 1
            evs = body.get("events", [])
            ev_rows, lines, problems, st = parse_events(evs, teams, affiliates)
            units, estimated = rundown.call_cost(h, cfg["usage_header"], len(evs) + st["prices_seen"])
            any_estimated = any_estimated or estimated
            budget.record(conn, PROVIDER, units=units, ok=True, department="stats", priority=priority,
                          http_status=200, latency_ms=int((time.time() - t0) * 1000))
            units_total += units
            hdrs.update(h)
            metas.append(body.get("meta"))
            for r in ev_rows:
                ev_all[r["provider_event_id"]] = r
            lines_all += lines
            problems_all += problems
            print(f"{day}: events={st['events']} with_markets={st['events_with_markets']} "
                  f"prices_seen={st['prices_seen']} kept={st['prices_kept']} "
                  f"non_main_skipped={st['non_main_skipped']} units={units:.0f}{' (estimated)' if estimated else ''}")

        snap_id = conn.execute(
            "insert into odds_snapshots (snapshot_window, provider, request_units, provider_delay_s)"
            " values (%s,%s,%s,%s) returning snapshot_id",
            (window, PROVIDER, units_total, cfg["delay_seconds"])).fetchone()[0]
        with conn.cursor() as cur:
            cur.executemany(
                "insert into provider_events (provider, provider_event_id, event_date_utc, status,"
                " home_team_id, away_team_id, home_name, away_name) values "
                "(%s,%s,%s,%s,%s,%s,%s,%s) on conflict (provider, provider_event_id) do update set "
                "status=excluded.status, event_date_utc=excluded.event_date_utc,"
                " home_team_id=excluded.home_team_id, away_team_id=excluded.away_team_id,"
                " last_seen_at=now()",
                [(PROVIDER, r["provider_event_id"], r["event_date_utc"], r["status"], r["home_team_id"],
                  r["away_team_id"], r["home_name"], r["away_name"]) for r in ev_all.values()])
            cur.executemany(
                "insert into odds_lines (snapshot_id, provider_event_id, book, market, side, line,"
                " price_american, price_decimal, provider_last_update) values "
                "(%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict do nothing",
                [(snap_id, l["provider_event_id"], l["book"], l["market"], l["side"], l["line"],
                  l["price_american"], l["price_decimal"], l["provider_last_update"]) for l in lines_all])
        emit(conn, agent="odds_clerk", department="stats", action="odds_snapshot", state="working",
             message=f"{window} snapshot {snap_id}: {len(lines_all)} lines, {units_total:.0f} units",
             target_type="odds_snapshot", target_id=str(snap_id),
             payload={"usage_headers": hdrs, "meta": metas, "problems": problems_all[:20],
                      "units_estimated": any_estimated})
        conn.commit()

    print(f"\nsnapshot_id={snap_id} window={window} lines={len(lines_all)} units={units_total:.0f}"
          f"{' (estimated)' if any_estimated else ''}")
    print("usage headers seen:", json.dumps(hdrs))
    print("meta:", json.dumps(metas, default=str)[:500])
    by = {}
    for l in lines_all:
        by.setdefault((l["market"], l["book"]), 0)
        by[(l["market"], l["book"])] += 1
    for (m, b), n in sorted(by.items()):
        print(f"  {m:8s} {b:11s} {n}")
    print(f"problems: {len(problems_all)}")
    for p in problems_all[:8]:
        print("   ", p)
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--window", default="adhoc", choices=["morning", "pretip", "closing", "adhoc"])
    ap.add_argument("--dates", nargs="*", help="UTC dates YYYY-MM-DD (default: today and tomorrow)")
    a = ap.parse_args()
    raise SystemExit(run(a.window, [dt.date.fromisoformat(d) for d in a.dates] if a.dates else None))
