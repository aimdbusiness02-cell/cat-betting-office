"""Config and env loading. Secrets come only from environment / local .env (git-ignored)."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


def load_env(path: Path | None = None) -> None:
    path = path or ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def env(name: str, required: bool = True) -> str | None:
    load_env()
    val = os.environ.get(name)
    if required and not val:
        raise RuntimeError(f"Missing environment variable {name} (set it in .env or GitHub secrets)")
    return val


@lru_cache(maxsize=None)
def limits() -> dict:
    return yaml.safe_load((ROOT / "config" / "limits.yaml").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def llm() -> dict:
    return yaml.safe_load((ROOT / "config" / "llm.yaml").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def sport(name: str = "nba") -> dict:
    return yaml.safe_load((ROOT / "config" / "sports" / f"{name}.yaml").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def books() -> dict:
    return yaml.safe_load((ROOT / "config" / "books.yaml").read_text(encoding="utf-8"))
