"""The scheduler tick. Runs every few minutes (GitHub Actions cron) and does whatever is due.

    python -m office.jobs.tick              # run what is due
    python -m office.jobs.tick --dry-run    # print the plan only (works on your PC: reads the database)
"""
from __future__ import annotations

import argparse
import datetime as dt
import traceback

from office.core.config import sport
from office.core.db import connect
from office.core.events import emit
from office.jobs import runlog
from office.jobs.planner import UTC, Game, Task, bucket, plan


def load_games(conn, now) -> list[Game]:
    rows = conn.execute(
        "select tipoff_utc, status, game_date_et from games where tipoff_utc is not null"
        " and tipoff_utc between %s and %s",
        (now - dt.timedelta(hours=8), now + dt.timedelta(hours=48))).fetchall()
    return [Game(r[0], r[1], r[2]) for r in rows]


def execute(task: Task) -> tuple[bool, dict]:
    if task.kind == "snapshot":
        from office.jobs import odds_snapshot
        rc = odds_snapshot.run(task.window, list(task.dates))
        if rc == 0:
            # Attach the new odds lines to our games. Database only, no provider call, so it costs no budget.
            from office.jobs import link_events
            link_rc = link_events.main()   # 1 = some events could not be linked; details are in events
            return True, {"rc": rc, "link_rc": link_rc}
        return False, {"rc": rc}
    if task.kind == "schedule":
        from office.jobs import schedule_sync as m
    elif task.kind == "results":
        from office.jobs import results_sync as m
    elif task.kind == "injuries":
        from office.jobs import injuries_sync as m
    else:
        raise ValueError(task.kind)
    rc = m.main()          # 0 = clean, 1 = finished with reported problems (details are in events)
    return True, {"rc": rc}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    now = dt.datetime.now(UTC)
    cfg = sport("nba")["tick"]

    with connect(autocommit=True) as conn:
        games = load_games(conn, now)
        pending = conn.execute(
            "select exists(select 1 from games g where status='final' and not exists"
            " (select 1 from game_team_stats s where s.game_id=g.game_id))").fetchone()[0]
        tasks = plan(now, games, runlog.done_keys(conn), cfg, stats_pending=pending)
        print(f"{now:%Y-%m-%d %H:%MZ} | games in view: {len(games)} | tasks due: {len(tasks)}")
        for t in tasks:
            print(f"  due: {t.kind:9s} window={t.window} dates={[str(d) for d in t.dates]} keys={[k[1] for k in t.keys]}")
        if args.dry_run:
            return 0

        ran, failed = [], []
        for t in tasks:
            claimed = [k for k in t.keys if runlog.claim(conn, *k)]
            if not claimed:
                print(f"  skip {t.kind}: already claimed by another run")
                continue
            try:
                ok, detail = execute(t)
            except Exception as e:  # noqa: BLE001
                ok, detail = False, {"error": f"{type(e).__name__}: {str(e)[:200]}"}
                traceback.print_exc(limit=2)
            for k in claimed:
                runlog.finish(conn, k[0], k[1], ok, detail)
            (ran if ok else failed).append(t.kind + (f":{t.window}" if t.window else ""))
        if ran or failed:
            emit(conn, agent="head_of_desk", department="management", action="tick",
                 state="working" if not failed else "waiting_data",
                 message=f"Tick: ran {ran or '-'}; failed {failed or '-'}",
                 payload={"ran": ran, "failed": failed}, severity="warn" if failed else "info")
        # heartbeat: the dashboard (and any watchdog) reads the newest 'tick' row
        hb = bucket(now, 5)
        conn.execute("insert into job_runs (job, window_key, status, finished_at) values ('tick',%s,'ok',now())"
                     " on conflict (job, window_key) do update set finished_at=now(), status='ok'", (hb,))
        print(f"ran: {ran} | failed: {failed}")
        return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())