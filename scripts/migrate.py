"""Apply db/migrations/*.sql in order. Safe to re-run. Prints no secrets."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env(ROOT / ".env")
dsn = os.environ.get("SUPABASE_DB_URL")
if not dsn:
    sys.exit("SUPABASE_DB_URL missing in .env")

import psycopg  # noqa: E402

files = sorted((ROOT / "db" / "migrations").glob("*.sql"))
with psycopg.connect(dsn, connect_timeout=20, autocommit=True) as conn:
    conn.execute(
        "create table if not exists schema_migrations "
        "(name text primary key, applied_at timestamptz not null default now())"
    )
    conn.execute("alter table schema_migrations enable row level security")
    done = {r[0] for r in conn.execute("select name from schema_migrations")}
    for f in files:
        if f.name in done:
            print(f"skip   {f.name} (already applied)")
            continue
        with conn.transaction():
            conn.execute(f.read_text(encoding="utf-8"))
            conn.execute("insert into schema_migrations(name) values (%s)", (f.name,))
        print(f"applied {f.name}")
    rows = conn.execute(
        "select c.relname, c.relrowsecurity from pg_class c "
        "join pg_namespace n on n.oid=c.relnamespace "
        "where n.nspname='public' and c.relkind='r' order by 1"
    ).fetchall()
    print(f"\npublic tables: {len(rows)}")
    for name, rls in rows:
        print(f"  {name:20s} RLS={'on' if rls else 'OFF'}")
