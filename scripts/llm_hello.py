"""Connectivity check for the free LLM tiers. Prints model ids and one tiny answer per model. Never prints a key.
Uses about 1 request per configured model (of 100-14,400 a day each). Calls go through the gateway and are logged.
    python scripts\\llm_hello.py                  # list real model ids, then one tiny call per configured model
    python scripts\\llm_hello.py --list-only      # only list ids (free, no quota used)
    python scripts\\llm_hello.py --models groq_gpt_oss_120b,gemma_4_31b"""
from __future__ import annotations

import argparse
import os
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from office.core.config import llm as llm_config, load_env  # noqa: E402
from office.llm import providers as prov  # noqa: E402
from office.llm.gateway import Gateway, LLMUnavailable  # noqa: E402
from office.llm.store import MemoryStore, PgStore  # noqa: E402

NOISE = re.compile(r"embed|tts|image|live|audio|robotics|computer|imagen|veo|lyria|transcribe|whisper|guard|orpheus", re.I)


def similar(model_id: str, ids: list[str]) -> list[str]:
    word = re.match(r"[a-z]+", model_id.split("/")[-1].lower())
    nums = re.findall(r"\d+(?:\.\d+)?", model_id)
    pool = [i for i in ids if word and word.group() in i.lower()]
    best = [i for i in pool if all(n in i for n in nums)]
    return (best or pool)[:5]


def list_ids(cfg: dict, providers: dict, wanted: dict) -> dict[str, list[str] | None]:
    found: dict[str, list[str] | None] = {}
    for pname in sorted({m["provider"] for m in wanted.values()}):
        try:
            ids = providers[pname].list_models()
        except prov.ProviderError as e:
            print(f"\n[{pname}] could not list models: {e}")
            found[pname] = None
            continue
        found[pname] = ids
        shown = [i for i in ids if not NOISE.search(i)]
        print(f"\n[{pname}] {len(ids)} models can generate text. Ids (audio/image/embedding hidden):")
        print("   " + ", ".join(shown))
    return found


def main(argv=None, gateway=None, providers=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list-only", action="store_true")
    ap.add_argument("--models", default="")
    a = ap.parse_args(argv)
    load_env()
    cfg = llm_config()
    only = [k.strip() for k in a.models.split(",") if k.strip()]
    wanted = {k: m for k, m in cfg["models"].items() if not only or k in only}
    if only and set(only) - set(cfg["models"]):
        print("unknown model keys:", sorted(set(only) - set(cfg["models"])))
        return 2
    providers = providers or {n: prov.build(c) for n, c in cfg["providers"].items()}
    found = list_ids(cfg, providers, wanted)

    print("\n== Configured ids vs the real list")
    missing = set()
    for k, m in wanted.items():
        ids = found.get(m["provider"])
        if ids is None:
            print(f"   {k:24} {m['id']:28} ? (list unavailable)")
        elif m["id"] in ids:
            print(f"   {k:24} {m['id']:28} FOUND")
        else:
            missing.add(k)
            print(f"   {k:24} {m['id']:28} NOT FOUND  similar: {similar(m['id'], ids) or 'none'}")
    if a.list_only:
        return 0

    if gateway is None:
        if os.environ.get("SUPABASE_DB_URL"):
            from office.core.db import connect
            store = PgStore(connect(autocommit=True))
            print("\n(usage is logged in the database)")
        else:
            store = MemoryStore()
            print("\n(no database configured: usage is NOT logged)")
        gateway = Gateway(store, cfg=cfg, providers=providers)

    print("\n== One tiny call per model")
    ok = bad = 0
    for k, m in wanted.items():
        if k in missing:
            print(f"   {k:24} SKIPPED (id not found: fix config/llm.yaml first)")
            continue
        try:
            r = gateway.complete_on(k, "You are a connectivity test.", "Reply with exactly one word: ok",
                                    department="hello", priority=0, max_tokens=300)
            ok += 1
            hdr = {h.replace("x-ratelimit-", ""): v for h, v in r.rate_headers.items()}
            print(f"   {k:24} OK   {r.latency_ms:5} ms  tokens in/out {r.tokens_in}/{r.tokens_out}  reply={r.text[:30]!r}")
            if hdr:
                print(f"   {'':24} headers: {hdr}")
        except LLMUnavailable as e:
            bad += 1
            print(f"   {k:24} FAIL {'; '.join(e.reasons)[:230]}")
    print(f"\n{ok} models answered, {bad} failed.")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
