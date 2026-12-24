"""Pure planner for the credit-limited odds source. No I/O. Decides what is due; every task carries the job_runs keys
it claims, which makes runs idempotent. Credits are spent only at three moments: a morning snapshot (once per ET game
day), a closing snapshot (once per tip-off cluster) and a results check (only when a finished game is waiting)."""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
UTC = dt.timezone.utc


@dataclass(frozen=True)
class Event:
    event_id: str
    commence: dt.datetime
    completed: bool


@dataclass(frozen=True)
class Task:
    kind: str                                  # events | odds | scores
    keys: tuple[tuple[str, str], ...]
    window: str | None = None                  # odds: morning | closing
    days: int = 1                              # scores: daysFrom


def stamp(t: dt.datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")


def bucket(now: dt.datetime, minutes: int) -> str:
    n = int(now.timestamp() // (minutes * 60))
    return stamp(dt.datetime.fromtimestamp(n * minutes * 60, tz=UTC))


def clusters(tips: list[dt.datetime], cluster_minutes: int) -> list[dt.datetime]:
    """First tip-off of each cluster; a tip within cluster_minutes of the cluster's first tip joins it."""
    out: list[dt.datetime] = []
    for t in sorted(set(tips)):
        if not out or (t - out[-1]).total_seconds() / 60 > cluster_minutes:
            out.append(t)
    return out


def plan(now: dt.datetime, events: list[Event], done: set[tuple[str, str]], cfg: dict) -> list[Task]:
    tasks: list[Task] = []
    upcoming = [e for e in events if e.commence > now and not e.completed]

    # 1. closing (most time-critical): one call per cluster whose first tip is inside the window
    lo, hi = cfg["closing_window_minutes"]
    due = []
    for anchor in clusters([e.commence for e in upcoming], cfg["cluster_minutes"]):
        m = (anchor - now).total_seconds() / 60
        key = ("oa_odds:closing", stamp(anchor))
        if lo <= m <= hi and key not in done:
            due.append(key)
    if due:
        tasks.append(Task("odds", tuple(due), "closing"))

    # 2. morning: once per ET date, only on a game day that still has games to come
    now_et = now.astimezone(ET)
    key = ("oa_odds:morning", now_et.date().isoformat())
    if (now_et.hour >= cfg["morning_et_hour"] and key not in done
            and any(e.commence.astimezone(ET).date() == now_et.date() for e in upcoming)):
        tasks.append(Task("odds", (key,), "morning"))

    # 3. results: only when a game that should be over is not yet completed
    after = dt.timedelta(minutes=cfg["scores_pending_after_minutes"])
    back = dt.timedelta(hours=cfg["scores_lookback_hours"])
    pending = [e for e in events if not e.completed and now - back <= e.commence <= now - after]
    k = ("oa_scores", bucket(now, cfg["scores_minutes"]))
    if pending and k not in done:
        oldest_hours = (now - min(e.commence for e in pending)).total_seconds() / 3600
        tasks.append(Task("scores", (k,), None, days=max(1, min(3, math.ceil(oldest_hours / 24)))))

    # 4. schedule refresh (free)
    k = ("oa_events", bucket(now, cfg["events_minutes"]))
    if k not in done:
        tasks.append(Task("events", (k,)))
    return tasks
