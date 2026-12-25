"""HTTP clients for the free LLM tiers. The API key goes in a header, never in the URL, and is never printed.
`session` is injectable so tests can run without a network."""
from __future__ import annotations

from dataclasses import dataclass, field

import requests

from office.core.config import env


class ProviderError(RuntimeError):
    """`called` is False when nothing was sent (for example a missing key), so it must not count against a quota."""

    def __init__(self, status: int | None, text: str, *, called: bool = True):
        super().__init__(f"HTTP {status}: {text[:200]}")
        self.status, self.called = status, called


@dataclass
class ProviderReply:
    text: str
    tokens_in: int | None = None
    tokens_out: int | None = None
    headers: dict = field(default_factory=dict)


def _rate_headers(resp) -> dict:
    return {k.lower(): v for k, v in resp.headers.items() if k.lower().startswith(("x-ratelimit", "retry-after"))}


def _key(key_env: str) -> str:
    try:
        return env(key_env)
    except RuntimeError:
        raise ProviderError(None, f"missing environment variable {key_env}", called=False) from None


def _send(session, method: str, url: str, **kw):
    try:
        return getattr(session, method)(url, timeout=60, **kw)
    except requests.RequestException as e:
        raise ProviderError(None, type(e).__name__) from None


class OpenAICompat:
    """Groq (and any other OpenAI-style chat completions endpoint)."""

    def __init__(self, base_url: str, key_env: str, session=None):
        self.base, self.key_env, self.s = base_url.rstrip("/"), key_env, session or requests

    def _h(self) -> dict:
        return {"Authorization": f"Bearer {_key(self.key_env)}", "Content-Type": "application/json"}

    def complete(self, model_id: str, system: str, user: str, *, max_tokens: int, temperature: float,
                 system_in_user: bool = False) -> ProviderReply:
        msgs = ([{"role": "user", "content": f"{system}\n\n{user}"}] if system_in_user else
                [{"role": "system", "content": system}, {"role": "user", "content": user}])
        r = _send(self.s, "post", f"{self.base}/chat/completions", headers=self._h(),
                  json={"model": model_id, "messages": msgs, "temperature": temperature,
                        "max_completion_tokens": max_tokens})
        if r.status_code != 200:
            raise ProviderError(r.status_code, r.text)
        d = r.json()
        try:
            choice = d["choices"][0]
            text = (choice["message"].get("content") or "").strip()
        except (KeyError, IndexError, TypeError):
            raise ProviderError(200, "unexpected response shape") from None
        u = d.get("usage") or {}
        if not text:
            raise ProviderError(200, f"empty reply (finish_reason={choice.get('finish_reason')}); "
                                     "a reasoning model may have used all max tokens thinking")
        return ProviderReply(text, u.get("prompt_tokens"), u.get("completion_tokens"), _rate_headers(r))

    def list_models(self) -> list[str]:
        r = _send(self.s, "get", f"{self.base}/models", headers=self._h())
        if r.status_code != 200:
            raise ProviderError(r.status_code, r.text)
        return sorted(m["id"] for m in r.json().get("data", []))


class Gemini:
    """Google Gemini API (generateContent). Gemma models do not take a system instruction: use system_in_user."""

    def __init__(self, base_url: str, key_env: str, session=None):
        self.base, self.key_env, self.s = base_url.rstrip("/"), key_env, session or requests

    def _h(self) -> dict:
        return {"x-goog-api-key": _key(self.key_env), "Content-Type": "application/json"}

    def complete(self, model_id: str, system: str, user: str, *, max_tokens: int, temperature: float,
                 system_in_user: bool = False) -> ProviderReply:
        body = {"contents": [{"role": "user", "parts": [{"text": f"{system}\n\n{user}" if system_in_user else user}]}],
                "generationConfig": {"maxOutputTokens": max_tokens, "temperature": temperature}}
        if not system_in_user:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        r = _send(self.s, "post", f"{self.base}/models/{model_id}:generateContent", headers=self._h(), json=body)
        if r.status_code != 200:
            raise ProviderError(r.status_code, r.text)
        d = r.json()
        try:
            cand = d["candidates"][0]
            parts = cand.get("content", {}).get("parts", [])
        except (KeyError, IndexError, TypeError):
            raise ProviderError(200, f"no candidates (promptFeedback={d.get('promptFeedback')})") from None
        text = "".join(p["text"] for p in parts if "text" in p and not p.get("thought")).strip()
        u = d.get("usageMetadata") or {}
        if not text:
            raise ProviderError(200, f"empty reply (finishReason={cand.get('finishReason')})")
        out = (u.get("candidatesTokenCount") or 0) + (u.get("thoughtsTokenCount") or 0)
        return ProviderReply(text, u.get("promptTokenCount"), out or None, _rate_headers(r))

    def list_models(self) -> list[str]:
        ids, token = [], None
        for _ in range(5):
            r = _send(self.s, "get", f"{self.base}/models", headers=self._h(),
                      params={"pageSize": 200, **({"pageToken": token} if token else {})})
            if r.status_code != 200:
                raise ProviderError(r.status_code, r.text)
            d = r.json()
            ids += [m["name"].removeprefix("models/") for m in d.get("models", [])
                    if "generateContent" in m.get("supportedGenerationMethods", [])]
            token = d.get("nextPageToken")
            if not token:
                break
        return sorted(ids)


def build(cfg: dict, session=None):
    kind = cfg["kind"]
    if kind == "openai_compat":
        return OpenAICompat(cfg["base_url"], cfg["key_env"], session)
    if kind == "gemini":
        return Gemini(cfg["base_url"], cfg["key_env"], session)
    raise ValueError(f"unknown provider kind {kind!r}")


class FakeProvider:
    """For tests: plays back a script of replies or errors, one per call, and records every call."""

    def __init__(self, script: list):
        self.script, self.calls = list(script), []

    def complete(self, model_id, system, user, *, max_tokens, temperature, system_in_user=False):
        self.calls.append({"model": model_id, "system": system, "user": user, "max_tokens": max_tokens})
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
