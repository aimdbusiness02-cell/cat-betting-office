"""Check Supabase connectivity. Prints pass/fail only, never secrets."""
import os
import sys
from pathlib import Path
from urllib.parse import urlparse


def load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env(Path(__file__).resolve().parents[1] / ".env")

ok = True
for name in ("SUPABASE_URL", "SUPABASE_SECRET_KEY", "SUPABASE_DB_URL"):
    present = bool(os.environ.get(name))
    print(f"{name}: {'set' if present else 'MISSING'}")
    ok = ok and present
if not ok:
    sys.exit("Fill the missing values in .env and run again.")

# 1) REST API reachability (status code only)
try:
    import requests

    key = os.environ["SUPABASE_SECRET_KEY"]
    r = requests.get(
        os.environ["SUPABASE_URL"].rstrip("/") + "/rest/v1/",
        headers={"apikey": key, "Authorization": f"Bearer {key}"},
        timeout=20,
    )
    print(f"REST API status: {r.status_code} ({'OK' if r.status_code == 200 else 'check key/URL'})")
except Exception as e:  # noqa: BLE001
    print(f"REST API: FAILED ({type(e).__name__})")

# 2) Direct Postgres connection
try:
    import psycopg

    dsn = os.environ["SUPABASE_DB_URL"]
    host = urlparse(dsn).hostname
    with psycopg.connect(dsn, connect_timeout=20) as conn:
        with conn.cursor() as cur:
            cur.execute("select current_database(), split_part(version(), ' ', 2)")
            db, ver = cur.fetchone()
            cur.execute(
                "select count(*) from information_schema.tables where table_schema='public'"
            )
            n = cur.fetchone()[0]
    print(f"Postgres: OK | host={host} | db={db} | postgres {ver} | public tables={n}")
except Exception as e:  # noqa: BLE001
    print(f"Postgres: FAILED ({type(e).__name__}): {str(e).splitlines()[0][:200]}")
