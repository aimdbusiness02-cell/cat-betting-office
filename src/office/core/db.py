"""Postgres connection (Supabase session pooler). Backend only; never used by the browser."""
from __future__ import annotations

import psycopg

from .config import env


def connect(autocommit: bool = False) -> psycopg.Connection:
    return psycopg.connect(env("SUPABASE_DB_URL"), connect_timeout=20, autocommit=autocommit)
