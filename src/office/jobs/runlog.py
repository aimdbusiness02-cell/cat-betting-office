"""job_runs helpers: claim a (job, window_key) so it runs at most once, even with overlapping ticks."""
from __future__ import annotations

import json

CLAIM = (
    "insert into job_runs (job, window_key, status, started_at) values (%s,%s,'running', now()) "
    "on conflict (job, window_key) do update set status='running', started_at=now(), finished_at=null, detail=null "
    "where job_runs.status='failed' or (job_runs.status='running' and job_runs.started_at < now() - interval '15 minutes') "
    "returning 1"
)


def claim(conn, job: str, key: str) -> bool:
    return conn.execute(CLAIM, (job, key)).fetchone() is not None


def finish(conn, job: str, key: str, ok: bool, detail: dict | None = None) -> None:
    conn.execute("update job_runs set status=%s, finished_at=now(), detail=%s::jsonb where job=%s and window_key=%s",
                 ("ok" if ok else "failed", json.dumps(detail or {}), job, key))


def done_keys(conn) -> set[tuple[str, str]]:
    return {(r[0], r[1]) for r in conn.execute(
        "select job, window_key from job_runs where status='ok' and started_at > now() - interval '3 days'")}
