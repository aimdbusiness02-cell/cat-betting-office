"""Usage log and answer cache. The Postgres version reuses budget_ledger (one row per call) and llm_cache."""
from __future__ import annotations

import datetime as dt

from office.gateway import budget

from .limits import Usage


class MemoryStore:
    """In-process store for tests and for runs without a database."""

    def __init__(self):
        self.rows: list[dict] = []
        self.cache: dict = {}

    def usage(self, model_key: str, now: dt.datetime, day_start: dt.datetime) -> Usage:
        # 5xx answers are the provider's own fault (for example 503 "high demand"): assumed not to use quota
        mine = [r for r in self.rows if r["model_key"] == model_key
                and (r["http_status"] is None or r["http_status"] < 500)]
        minute = [r for r in mine if now - dt.timedelta(seconds=60) < r["ts"] <= now]
        day = [r for r in mine if day_start <= r["ts"] <= now]
        t = lambda rs: sum((r["tokens_in"] or 0) + (r["tokens_out"] or 0) for r in rs)  # noqa: E731
        return Usage(len(minute), t(minute), len(day), t(day))

    def record(self, *, now, provider, model_key, department, priority, ok, http_status, latency_ms,
               tokens_in, tokens_out) -> None:
        self.rows.append(dict(ts=now, provider=provider, model_key=model_key, department=department,
                              priority=priority, ok=ok, http_status=http_status, latency_ms=latency_ms,
                              tokens_in=tokens_in, tokens_out=tokens_out))

    def cache_get(self, key: str, now: dt.datetime):
        hit = self.cache.get(key)
        return hit[0] if hit and hit[1] > now else None

    def cache_put(self, key: str, provider: str, payload: dict, now: dt.datetime, ttl_minutes: float) -> None:
        self.cache[key] = (payload, now + dt.timedelta(minutes=ttl_minutes))


class PgStore:
    """Postgres store. Calls are logged with the database clock, so `now` is only used for the windows."""

    def __init__(self, conn):
        self.conn = conn

    def usage(self, model_key: str, now: dt.datetime, day_start: dt.datetime) -> Usage:
        row = self.conn.execute(
            """select count(*) filter (where ts > %(now)s - interval '60 seconds'),
                      coalesce(sum(t) filter (where ts > %(now)s - interval '60 seconds'), 0),
                      count(*) filter (where ts >= %(ds)s),
                      coalesce(sum(t) filter (where ts >= %(ds)s), 0)
               from (select ts, coalesce(tokens_in, 0) + coalesce(tokens_out, 0) as t
                       from budget_ledger
                      where model = %(m)s and coalesce(cache_hit, false) = false
                        and coalesce(http_status, 0) < 500
                        and ts >= least(%(ds)s, %(now)s - interval '60 seconds')) x""",
            {"now": now, "ds": day_start, "m": model_key}).fetchone()
        return Usage(int(row[0]), int(row[1]), int(row[2]), int(row[3]))

    def record(self, *, now, provider, model_key, department, priority, ok, http_status, latency_ms,
               tokens_in, tokens_out) -> None:
        budget.record(self.conn, provider, units=1, ok=ok, department=department, priority=priority,
                      http_status=http_status, latency_ms=latency_ms, model=model_key,
                      tokens_in=tokens_in, tokens_out=tokens_out)

    def cache_get(self, key: str, now: dt.datetime):
        row = self.conn.execute("select response from llm_cache where key_hash = %s "
                                "and (expires_at is null or expires_at > %s)", (key, now)).fetchone()
        return row[0] if row else None

    def cache_put(self, key: str, provider: str, payload: dict, now: dt.datetime, ttl_minutes: float) -> None:
        from psycopg.types.json import Jsonb
        self.conn.execute(
            "insert into llm_cache (key_hash, provider, response, created_at, expires_at) values (%s,%s,%s,%s,%s) "
            "on conflict (key_hash) do update set provider = excluded.provider, response = excluded.response, "
            "created_at = excluded.created_at, expires_at = excluded.expires_at",
            (key, provider, Jsonb(payload), now, now + dt.timedelta(minutes=ttl_minutes)))
