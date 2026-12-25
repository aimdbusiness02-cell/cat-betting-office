"""The one door to every LLM. Checks the model's free-tier budget before a call, logs it after, falls back down the
role's chain, and raises LLMUnavailable when nothing is left (the caller then uses its rule-based path: no bet)."""
from __future__ import annotations

import dataclasses
import datetime as dt
import hashlib
import json
import time
from dataclasses import dataclass, field

from office.core.config import llm as llm_config

from . import providers as prov
from .limits import day_start, decide, est_tokens
from .providers import ProviderError


class LLMUnavailable(RuntimeError):
    def __init__(self, what: str, reasons: list[str]):
        super().__init__(f"no LLM available for {what}: " + "; ".join(reasons))
        self.reasons = reasons


@dataclass(frozen=True)
class LLMResult:
    text: str
    model_key: str
    model_id: str
    provider: str
    tokens_in: int | None
    tokens_out: int | None
    latency_ms: int
    fallback_depth: int = 0          # 0 = the role's first choice answered
    cache_hit: bool = False
    rate_headers: dict = field(default_factory=dict)


class Gateway:
    def __init__(self, store, cfg: dict | None = None, providers: dict | None = None, clock=None):
        self.cfg = cfg or llm_config()
        self.store = store
        self.providers = providers if providers is not None else {
            name: prov.build(pc) for name, pc in self.cfg["providers"].items()}
        self.clock = clock or (lambda: dt.datetime.now(dt.timezone.utc))

    # ---- public ----
    def complete(self, role: str, system: str, user: str, *, department: str, priority: int = 1,
                 max_tokens: int | None = None, temperature: float = 0.2, avoid: tuple = (),
                 cache_minutes: float | None = None) -> LLMResult:
        chain = self.cfg["roles"][role]
        ckey = self._cache_key(role, system, user, max_tokens, temperature)
        ttl = self.cfg["cache_minutes"] if cache_minutes is None else cache_minutes
        if ttl:
            hit = self.store.cache_get(ckey, self.clock())
            if hit and hit["model_key"] not in avoid:
                return LLMResult(hit["text"], hit["model_key"], hit["model_id"], hit["provider"], hit["tokens_in"],
                                 hit["tokens_out"], 0, hit["fallback_depth"], True)
        reasons = []
        for depth, key in enumerate(chain):
            if key in avoid:
                reasons.append(f"{key}: avoided (the Skeptic must not share the Analyst's model)")
                continue
            res, why = self._try(key, system, user, department, priority, max_tokens, temperature)
            if res is not None:
                res = dataclasses.replace(res, fallback_depth=depth)
                if ttl:
                    self.store.cache_put(ckey, res.provider, {
                        "text": res.text, "model_key": res.model_key, "model_id": res.model_id,
                        "provider": res.provider, "tokens_in": res.tokens_in, "tokens_out": res.tokens_out,
                        "fallback_depth": depth}, self.clock(), ttl)
                return res
            reasons.append(why)
        raise LLMUnavailable(f"role {role!r}", reasons)

    def complete_on(self, model_key: str, system: str, user: str, *, department: str, priority: int = 1,
                    max_tokens: int | None = None, temperature: float = 0.2) -> LLMResult:
        """One specific model, still budget-checked and logged (used by the connectivity check)."""
        res, why = self._try(model_key, system, user, department, priority, max_tokens, temperature)
        if res is None:
            raise LLMUnavailable(f"model {model_key!r}", [why])
        return res

    # ---- internals ----
    def _cache_key(self, role, system, user, max_tokens, temperature) -> str:
        blob = json.dumps([role, system, user, max_tokens, temperature], ensure_ascii=False)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    def _try(self, key, system, user, department, priority, max_tokens, temperature):
        cfg = self.cfg
        m = cfg["models"][key]
        pname = m["provider"]
        max_out = max_tokens or cfg["default_max_output_tokens"]
        now = self.clock()
        usage = self.store.usage(key, now, day_start(now, cfg["providers"][pname]["day_reset_tz"]))
        d = decide(m, usage, est_tokens(system, user, max_out), priority, cfg["safety_margin"], cfg["reserve_fraction"])
        if not d.ok:
            return None, f"{key}: {d.reason}"
        t0 = time.monotonic()
        try:
            reply = self.providers[pname].complete(m["id"], system, user, max_tokens=max_out, temperature=temperature,
                                                   system_in_user=bool(m.get("system_in_user")))
        except ProviderError as e:
            if e.called:
                self.store.record(now=self.clock(), provider=pname, model_key=key, department=department,
                                  priority=priority, ok=False, http_status=e.status,
                                  latency_ms=int((time.monotonic() - t0) * 1000), tokens_in=None, tokens_out=None)
            return None, f"{key}: provider error {e.status} {str(e)[:120]}"
        ms = int((time.monotonic() - t0) * 1000)
        self.store.record(now=self.clock(), provider=pname, model_key=key, department=department, priority=priority,
                          ok=True, http_status=200, latency_ms=ms, tokens_in=reply.tokens_in,
                          tokens_out=reply.tokens_out)
        return LLMResult(reply.text, key, m["id"], pname, reply.tokens_in, reply.tokens_out, ms,
                         rate_headers=reply.headers), ""
