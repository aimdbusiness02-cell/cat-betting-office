"""LLM gateway tests. No network and no database: fake providers, fake HTTP session, in-memory store."""
import datetime as dt
import re

import pytest

from office.core.config import llm as llm_config
from office.llm import limits as L
from office.llm import providers as P
from office.llm.gateway import Gateway, LLMUnavailable
from office.llm.store import MemoryStore

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
CFG = llm_config()
M = {"rpm": 10, "rpd": 100, "tpm": 8000, "tpd": 200000}   # the Groq numbers
MARGIN, RESERVE = 0.8, 0.25


# ---------- config ----------
def test_config_is_consistent():
    assert 0 < CFG["safety_margin"] <= 1 and 0 <= CFG["reserve_fraction"] < 1
    for key, m in CFG["models"].items():
        assert m["provider"] in CFG["providers"], key
        assert m["rpm"] > 0 and m["rpd"] > 0 and m["tpm"] > 0, key
        assert m.get("tpd") is None or m["tpd"] > 0, key
    for role, chain in CFG["roles"].items():
        assert chain and all(k in CFG["models"] for k in chain), role
        assert len(set(chain)) == len(chain), role
    for p in CFG["providers"].values():
        assert re.fullmatch(r"[A-Z][A-Z0-9_]*_API_KEY", p["key_env"])


def test_config_holds_no_secret_values():
    text = open("config/llm.yaml", encoding="utf-8").read()
    assert not re.search(r"(gsk_|AIza|sk-)[A-Za-z0-9_-]{10,}", text)


def test_analyst_and_skeptic_chains_start_on_different_providers():
    a, s = CFG["roles"]["analyst"][0], CFG["roles"]["skeptic"][0]
    assert CFG["models"][a]["provider"] != CFG["models"][s]["provider"]


# ---------- pure limit rules ----------
def test_allows_a_fresh_model():
    assert L.decide(M, L.Usage(), 1000, 1, MARGIN, RESERVE).ok


def test_requests_per_minute_margin():
    assert L.decide(M, L.Usage(req_min=7), 500, 1, MARGIN, RESERVE).ok          # 8 allowed (80% of 10)
    d = L.decide(M, L.Usage(req_min=8), 500, 1, MARGIN, RESERVE)
    assert not d.ok and "per-minute" in d.reason


def test_tokens_per_minute_and_oversized_prompt():
    assert not L.decide(M, L.Usage(tok_min=6000), 1000, 1, MARGIN, RESERVE).ok   # 7000 > 6400
    d = L.decide(M, L.Usage(), 7000, 1, MARGIN, RESERVE)
    assert not d.ok and "larger than" in d.reason


def test_daily_caps_and_reserve():
    assert not L.decide(M, L.Usage(req_day=80), 500, 0, MARGIN, RESERVE).ok      # 80% of 100 used, even priority 0
    assert not L.decide(M, L.Usage(tok_day=159_900), 500, 0, MARGIN, RESERVE).ok  # 160K token budget
    # reserve: normal calls stop at 60 of 80 requests, bet-critical calls may go on
    assert not L.decide(M, L.Usage(req_day=60), 500, 1, MARGIN, RESERVE).ok
    assert L.decide(M, L.Usage(req_day=60), 500, 0, MARGIN, RESERVE).ok


def test_unknown_daily_tokens_is_not_enforced():
    g = {"rpm": 15, "rpd": 500, "tpm": 250000, "tpd": None}
    assert L.decide(g, L.Usage(tok_day=10**9), 500, 1, MARGIN, RESERVE).ok


def test_day_start_uses_the_provider_timezone():
    assert L.day_start(NOW, "UTC") == dt.datetime(2026, 12, 25, 0, 0, tzinfo=UTC)
    # 12:00 UTC on Dec 25 is 04:00 in Los Angeles (UTC-8): that day began at 08:00 UTC
    assert L.day_start(NOW, "America/Los_Angeles") == dt.datetime(2026, 12, 25, 8, 0, tzinfo=UTC)
    early = dt.datetime(2026, 12, 25, 3, 0, tzinfo=UTC)                          # 19:00 Dec 24 in LA
    assert L.day_start(early, "America/Los_Angeles") == dt.datetime(2026, 12, 24, 8, 0, tzinfo=UTC)


def test_token_estimate_is_pessimistic():
    assert L.est_tokens("a" * 300, "b" * 300, 100) == 300


# ---------- gateway ----------
def _cfg(**over):
    cfg = {"safety_margin": 0.8, "reserve_fraction": 0.25, "default_max_output_tokens": 100, "cache_minutes": 60,
           "providers": {"p1": {"day_reset_tz": "UTC"}, "p2": {"day_reset_tz": "UTC"}},
           "models": {"a": {"provider": "p1", "id": "id-a", **M}, "b": {"provider": "p2", "id": "id-b", **M},
                      "c": {"provider": "p2", "id": "id-c", **M}},
           "roles": {"r": ["a", "b", "c"]}}
    cfg.update(over)
    return cfg


def _gw(p1, p2, store=None, clock_list=None):
    t = {"now": NOW}
    gw = Gateway(store or MemoryStore(), cfg=_cfg(), providers={"p1": p1, "p2": p2}, clock=lambda: t["now"])
    gw._t = t
    return gw


def ok(text="hi", tin=50, tout=10):
    return P.ProviderReply(text, tin, tout)


def test_first_choice_answers_and_is_logged():
    p1, p2 = P.FakeProvider([ok()]), P.FakeProvider([])
    gw = _gw(p1, p2)
    r = gw.complete("r", "sys", "user", department="research")
    assert (r.model_key, r.fallback_depth, r.text, r.cache_hit) == ("a", 0, "hi", False)
    row = gw.store.rows[0]
    assert (row["model_key"], row["ok"], row["tokens_in"], row["tokens_out"], row["department"]) == ("a", True, 50, 10, "research")


def test_falls_back_when_provider_errors_and_logs_the_failure():
    p1, p2 = P.FakeProvider([P.ProviderError(429, "slow down")]), P.FakeProvider([ok("from b")])
    gw = _gw(p1, p2)
    r = gw.complete("r", "s", "u", department="research")
    assert (r.model_key, r.fallback_depth, r.text) == ("b", 1, "from b")
    assert [(x["model_key"], x["ok"], x["http_status"]) for x in gw.store.rows] == [("a", False, 429), ("b", True, 200)]


def test_over_budget_model_is_skipped_without_calling_it():
    store = MemoryStore()
    for _ in range(8):   # 8 calls in the last minute = the margin for rpm 10
        store.record(now=NOW - dt.timedelta(seconds=10), provider="p1", model_key="a", department="x", priority=1,
                     ok=True, http_status=200, latency_ms=1, tokens_in=10, tokens_out=1)
    p1, p2 = P.FakeProvider([]), P.FakeProvider([ok("b answers")])
    r = _gw(p1, p2, store).complete("r", "s", "u", department="research")
    assert r.model_key == "b" and p1.calls == []


def test_server_errors_do_not_count_against_the_quota():
    store = MemoryStore()
    for status in (503, 503, 500):
        store.record(now=NOW - dt.timedelta(seconds=5), provider="p1", model_key="a", department="x", priority=1,
                     ok=False, http_status=status, latency_ms=1, tokens_in=None, tokens_out=None)
    store.record(now=NOW - dt.timedelta(seconds=5), provider="p1", model_key="a", department="x", priority=1,
                 ok=False, http_status=429, latency_ms=1, tokens_in=None, tokens_out=None)
    assert store.usage("a", NOW, L.day_start(NOW, "UTC")).req_min == 1      # only the 429 counts


def test_budget_frees_up_after_a_minute():
    store = MemoryStore()
    for _ in range(8):
        store.record(now=NOW - dt.timedelta(seconds=90), provider="p1", model_key="a", department="x", priority=1,
                     ok=True, http_status=200, latency_ms=1, tokens_in=10, tokens_out=1)
    p1 = P.FakeProvider([ok()])
    assert _gw(p1, P.FakeProvider([]), store).complete("r", "s", "u", department="r").model_key == "a"


def test_everything_exhausted_raises_with_every_reason():
    errs = lambda: P.FakeProvider([P.ProviderError(500, "boom")])  # noqa: E731
    gw = _gw(errs(), P.FakeProvider([P.ProviderError(503, "down"), P.ProviderError(500, "boom")]))
    with pytest.raises(LLMUnavailable) as e:
        gw.complete("r", "s", "u", department="research")
    assert len(e.value.reasons) == 3 and "a:" in e.value.reasons[0] and "c:" in e.value.reasons[2]


def test_avoid_keeps_the_skeptic_off_the_analysts_model():
    p1, p2 = P.FakeProvider([]), P.FakeProvider([ok("skeptic")])
    r = _gw(p1, p2).complete("r", "s", "u", department="research", avoid=("a",))
    assert r.model_key == "b" and p1.calls == []


def test_missing_key_is_not_counted_as_a_call():
    p1 = P.FakeProvider([P.ProviderError(None, "missing environment variable X", called=False)])
    gw = _gw(p1, P.FakeProvider([ok()]))
    assert gw.complete("r", "s", "u", department="r").model_key == "b"
    assert [x["model_key"] for x in gw.store.rows] == ["b"]


def test_identical_prompt_is_served_from_cache_and_costs_nothing():
    p1 = P.FakeProvider([ok("first")])
    gw = _gw(p1, P.FakeProvider([]))
    r1 = gw.complete("r", "s", "u", department="r")
    r2 = gw.complete("r", "s", "u", department="r")
    assert r2.cache_hit and r2.text == "first" and len(p1.calls) == 1 and len(gw.store.rows) == 1
    gw._t["now"] = NOW + dt.timedelta(minutes=61)            # cache expired
    gw.providers["p1"].script.append(ok("second"))
    assert gw.complete("r", "s", "u", department="r").text == "second"
    assert r1.cache_hit is False


def test_cache_can_be_bypassed():
    p1 = P.FakeProvider([ok("one"), ok("two")])
    gw = _gw(p1, P.FakeProvider([]))
    gw.complete("r", "s", "u", department="r", cache_minutes=0)
    assert gw.complete("r", "s", "u", department="r", cache_minutes=0).text == "two"


def test_complete_on_checks_the_budget_too():
    gw = _gw(P.FakeProvider([ok()]), P.FakeProvider([]))
    assert gw.complete_on("a", "s", "u", department="hello").model_key == "a"
    with pytest.raises(LLMUnavailable):
        gw.complete_on("a", "s", "x" * 30000, department="hello")   # ~10K tokens > per-minute budget


# ---------- HTTP clients (fake session) ----------
class Resp:
    def __init__(self, status=200, data=None, headers=None, text=""):
        self.status_code, self._d, self.headers, self.text = status, data or {}, headers or {}, text

    def json(self):
        return self._d


class Session:
    def __init__(self, resp):
        self.resp, self.sent = resp, []

    def post(self, url, **kw):
        self.sent.append(("post", url, kw))
        return self.resp

    def get(self, url, **kw):
        self.sent.append(("get", url, kw))
        return self.resp


SECRET = "TESTKEY-not-a-real-key-123"


@pytest.fixture()
def key(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", SECRET)
    monkeypatch.setenv("GEMINI_API_KEY", SECRET)


def test_openai_compat_request_and_parse(key):
    s = Session(Resp(data={"choices": [{"message": {"content": " ok "}, "finish_reason": "stop"}],
                           "usage": {"prompt_tokens": 12, "completion_tokens": 3}},
                     headers={"X-RateLimit-Remaining-Requests": "99", "Date": "x"}))
    r = P.OpenAICompat("https://api.example/v1", "GROQ_API_KEY", s).complete("m/x", "sys", "usr", max_tokens=50, temperature=0.1)
    assert (r.text, r.tokens_in, r.tokens_out) == ("ok", 12, 3)
    assert r.headers == {"x-ratelimit-remaining-requests": "99"}
    _, url, kw = s.sent[0]
    assert url == "https://api.example/v1/chat/completions" and SECRET not in url
    assert kw["headers"]["Authorization"] == f"Bearer {SECRET}"
    assert kw["json"]["model"] == "m/x" and kw["json"]["messages"][0] == {"role": "system", "content": "sys"}


def test_openai_compat_errors_never_echo_the_key(key):
    s = Session(Resp(status=429, text="rate limited " + "x" * 500))
    with pytest.raises(P.ProviderError) as e:
        P.OpenAICompat("https://a/v1", "GROQ_API_KEY", s).complete("m", "s", "u", max_tokens=5, temperature=0)
    assert e.value.status == 429 and SECRET not in str(e.value) and len(str(e.value)) < 260


def test_empty_reply_is_an_error(key):
    s = Session(Resp(data={"choices": [{"message": {"content": None}, "finish_reason": "length"}]}))
    with pytest.raises(P.ProviderError, match="empty reply"):
        P.OpenAICompat("https://a/v1", "GROQ_API_KEY", s).complete("m", "s", "u", max_tokens=5, temperature=0)


def test_gemini_request_and_parse(key):
    d = {"candidates": [{"content": {"parts": [{"text": "hello "}, {"text": "world", "thought": False}]}}],
         "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 4, "thoughtsTokenCount": 6}}
    s = Session(Resp(data=d))
    r = P.Gemini("https://g/v1beta", "GEMINI_API_KEY", s).complete("gem-x", "sys", "usr", max_tokens=50, temperature=0.2)
    assert (r.text, r.tokens_in, r.tokens_out) == ("hello world", 20, 10)
    _, url, kw = s.sent[0]
    assert url == "https://g/v1beta/models/gem-x:generateContent" and SECRET not in url
    assert kw["headers"]["x-goog-api-key"] == SECRET
    assert kw["json"]["systemInstruction"] == {"parts": [{"text": "sys"}]}


def test_gemma_gets_the_system_text_inside_the_user_message(key):
    s = Session(Resp(data={"candidates": [{"content": {"parts": [{"text": "x"}]}}]}))
    P.Gemini("https://g", "GEMINI_API_KEY", s).complete("gemma", "SYS", "USR", max_tokens=5, temperature=0, system_in_user=True)
    body = s.sent[0][2]["json"]
    assert "systemInstruction" not in body and body["contents"][0]["parts"][0]["text"] == "SYS\n\nUSR"


def test_thought_parts_are_dropped(key):
    d = {"candidates": [{"content": {"parts": [{"text": "secret thinking", "thought": True}, {"text": "answer"}]}}]}
    r = P.Gemini("https://g", "GEMINI_API_KEY", Session(Resp(data=d))).complete("m", "s", "u", max_tokens=5, temperature=0)
    assert r.text == "answer"


def test_missing_key_is_a_provider_error_that_was_not_called(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr("office.llm.providers.env", lambda name: (_ for _ in ()).throw(RuntimeError("Missing environment variable " + name)))
    with pytest.raises(P.ProviderError) as e:
        P.OpenAICompat("https://a/v1", "GROQ_API_KEY", Session(Resp())).complete("m", "s", "u", max_tokens=5, temperature=0)
    assert e.value.called is False and e.value.status is None


def test_list_models(key):
    g = Session(Resp(data={"models": [{"name": "models/gemini-x", "supportedGenerationMethods": ["generateContent"]},
                                       {"name": "models/embed", "supportedGenerationMethods": ["embedContent"]}]}))
    assert P.Gemini("https://g", "GEMINI_API_KEY", g).list_models() == ["gemini-x"]
    q = Session(Resp(data={"data": [{"id": "b/two"}, {"id": "a/one"}]}))
    assert P.OpenAICompat("https://a/v1", "GROQ_API_KEY", q).list_models() == ["a/one", "b/two"]
