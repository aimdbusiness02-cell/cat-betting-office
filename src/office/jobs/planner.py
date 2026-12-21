"""Pure scheduler planner: given the clock, the games table and what already ran, decide what is due.
No I/O. Every task carries the job_runs keys it will claim, which makes runs idempotent."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
UTC = dt.timezone.utc


@dataclass(frozen=True)
class Game:
    tipoff_utc: dt.datetime
    status: str
    game_date_et: dt.date


@dataclass(frozen=True)
class Task:
    kind: str                                   # snapshot | schedule | results | injuries
    keys: tuple[tuple[str, str], ...]           # (job, window_key) pairs to claim and mark
    window: str | None = None                   # snapshot window label
    dates: tuple[dt.date, ...] = ()             # UTC dates to ask the odds provider for


def stamp(t: dt.datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")


def bucket(now: dt.datetime, minutes: int) -> str:
    n = int(now.timestamp() // (minutes * 60))
    return stamp(dt.datetime.fromtimestamp(n * minutes * 60, tz=UTC))


def plan(now: dt.datetime, games: list[Game], done: set[tuple[str, str]], cfg: dict,
         *, stats_pending: bool) -> list[Task]:
    tasks: list[Task] = []
    upcoming = [g for g in games if g.status == "scheduled" and g.tipoff_utc > now]
    mins = lambda g: (g.tipoff_utc - now).total_seconds() / 60  # noqa: E731

    # closing first (most time-critical), then pre-tip, then morning
    for window in ("closing", "pretip"):
        lo, hi = cfg[f"{window}_window_minutes"]
        tips = sorted({g.tipoff_utc for g in upcoming if lo <= mins(g) <= hi})
        # Closing repeats once per 5-minute bucket inside its window, so a late or dropped tick cannot lose it;
        # the LAST snapshot before tip-off is the closing reference. Pre-tip is taken once per tip time.
        suffix = f"#{bucket(now, 5)}" if window == "closing" else ""
        pending = [(t, (f"snapshot:{window}", stamp(t) + suffix)) for t in tips
                   if (f"snapshot:{window}", stamp(t) + suffix) not in done]
        if pending:
            tasks.append(Task("snapshot", tuple(k for _, k in pending), window,
                              tuple(sorted({t.astimezone(UTC).date() for t, _ in pending}))))

    now_et = now.astimezone(ET)
    key = ("snapshot:morning", now_et.date().isoformat())
    if (now_et.hour >= cfg["morning_et_hour"] and key not in done
            and any(g.game_date_et == now_et.date() for g in upcoming)):
        today = now.astimezone(UTC).date()
        tasks.append(Task("snapshot", (key,), "morning", (today, today + dt.timedelta(days=1))))

    horizon = now + dt.timedelta(hours=cfg["active_lookahead_hours"])
    active = any(g.status in ("scheduled", "live") and now - dt.timedelta(hours=6) <= g.tipoff_utc <= horizon
                 for g in games)
    for kind, job, a_min, i_min in (
            ("schedule", "schedule_sync", cfg["schedule_sync_minutes_active"], cfg["schedule_sync_minutes_idle"]),):
        k = (job, bucket(now, a_min if active else i_min))
        if k not in done:
            tasks.append(Task(kind, (k,)))
    if stats_pending:
        k = ("results_sync", bucket(now, cfg["results_minutes"]))
        if k not in done:
            tasks.append(Task("results", (k,)))
    k = ("injuries_sync", bucket(now, cfg["injuries_minutes_active"] if active else cfg["injuries_minutes_idle"]))
    if k not in done:
        tasks.append(Task("injuries", (k,)))
    return tasks
