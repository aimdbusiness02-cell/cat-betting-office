"""API budget gateway core: every paid/limited call is checked before and recorded after.
Caps come from config/limits.yaml. Priority 0 = bet-critical (pre-tip, closing); higher = less urgent.
Non-critical calls may not touch the share of the daily cap reserved for the pre-tip window."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from office.core.config import limits


@dataclass(frozen=True)
class Decision:
    ok: bool
    reason: str = "ok"


def decide(*, units: float, priority: int, used_today: float, used_month: float,
           daily_cap: float, monthly_cap: float, reserve_fraction: float) -> Decision:
    if used_month + units > monthly_cap:
        return Decision(False, f"monthly cap {monthly_cap:g} would be exceeded")
    if used_today + units > daily_cap:
        return Decision(False, f"daily cap {daily_cap:g} would be exceeded")
    if priority > 0 and used_today + units > daily_cap * (1 - reserve_fraction):
        return Decision(False, "remaining daily budget is reserved for bet-critical (pre-tip) calls")
    return Decision(True)


def _today() -> dt.date:
    return dt.datetime.now(dt.timezone.utc).date()


def usage(conn, provider: str) -> tuple[float, float]:
    today = _today()
    day = conn.execute("select coalesce(sum(units),0) from budget_daily where provider=%s and day=%s",
                       (provider, today)).fetchone()[0]
    month = conn.execute("select coalesce(sum(units),0) from budget_daily where provider=%s and day>=%s",
                         (provider, today.replace(day=1))).fetchone()[0]
    return float(day), float(month)


def check(conn, provider: str, *, units: float | None = None, priority: int = 1) -> Decision:
    cfg = limits()["odds"][provider]
    units = cfg["assumed_cost_per_call"] if units is None else units
    used_today, used_month = usage(conn, provider)
    return decide(units=units, priority=priority, used_today=used_today, used_month=used_month,
                  daily_cap=cfg["our_daily_cap"], monthly_cap=cfg["our_monthly_cap"],
                  reserve_fraction=limits()["reserves"]["pretip_fraction"])


def record(conn, provider: str, *, units: float, ok: bool, department: str, priority: int = 1,
           http_status: int | None = None, latency_ms: int | None = None, model: str = "",
           cache_hit: bool = False, tokens_in: int | None = None, tokens_out: int | None = None) -> None:
    conn.execute(
        "insert into budget_ledger (provider, model, department, priority, units, ok, cache_hit,"
        " http_status, latency_ms, tokens_in, tokens_out) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (provider, model, department, priority, units, ok, cache_hit, http_status, latency_ms, tokens_in, tokens_out))
    conn.execute(
        "insert into budget_daily (day, provider, model, department, calls, units) "
        "values (%s,%s,%s,%s,1,%s) on conflict (day, provider, model, department) "
        "do update set calls = budget_daily.calls + 1, units = budget_daily.units + excluded.units",
        (_today(), provider, model, department, units))
