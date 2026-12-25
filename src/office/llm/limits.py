"""Pure rules for free-tier LLM limits. No network, no database."""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from office.gateway.budget import Decision


@dataclass(frozen=True)
class Usage:
    req_min: int = 0   # calls in the last 60 s
    tok_min: int = 0   # tokens (in + out) in the last 60 s
    req_day: int = 0   # calls since the provider's day started
    tok_day: int = 0


def effective(limit: int | None, margin: float) -> int | None:
    return None if limit is None else math.floor(limit * margin)


def est_tokens(system: str, user: str, max_out: int) -> int:
    """Deliberately pessimistic (3 characters per token) so we under-use the limit rather than hit it."""
    return math.ceil((len(system) + len(user)) / 3) + max_out


def day_start(now: dt.datetime, tzname: str) -> dt.datetime:
    """Start of the provider's current day (local midnight in its reset timezone), as UTC."""
    local = now.astimezone(ZoneInfo(tzname))
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(dt.timezone.utc)


def decide(model: dict, usage: Usage, est: int, priority: int, margin: float, reserve: float) -> Decision:
    rpm, tpm = effective(model.get("rpm"), margin), effective(model.get("tpm"), margin)
    rpd, tpd = effective(model.get("rpd"), margin), effective(model.get("tpd"), margin)
    if tpm is not None and est > tpm:
        return Decision(False, f"prompt (~{est} tokens) is larger than the tokens-per-minute budget {tpm}")
    if rpm is not None and usage.req_min + 1 > rpm:
        return Decision(False, f"requests-per-minute budget {rpm} used")
    if tpm is not None and usage.tok_min + est > tpm:
        return Decision(False, f"tokens-per-minute budget {tpm} would be exceeded")
    if rpd is not None and usage.req_day + 1 > rpd:
        return Decision(False, f"requests-per-day budget {rpd} used")
    if tpd is not None and usage.tok_day + est > tpd:
        return Decision(False, f"tokens-per-day budget {tpd} would be exceeded")
    if priority > 0:
        if rpd is not None and usage.req_day + 1 > math.floor(rpd * (1 - reserve)):
            return Decision(False, "rest of the daily requests is reserved for bet-critical calls")
        if tpd is not None and usage.tok_day + est > math.floor(tpd * (1 - reserve)):
            return Decision(False, "rest of the daily tokens is reserved for bet-critical calls")
    return Decision(True)
