"""The retired data layer is locked away, and no active code touches it."""
import os
import pathlib
import re

import pytest

from office.core.config import ROOT, load_env

load_env()
RETIRED = ["games", "game_team_stats", "game_provider_ids", "odds_lines", "odds_snapshots", "provider_events", "injuries"]
ACTIVE = (["src/office/betting", "src/office/model", "src/office/gateway", "src/office/providers/oddsapi.py",
           "src/office/sports/nba/oa_parse.py", "src/office/sports/nba/oa_store.py", "src/office/sports/nba/market_csv.py",
           "src/office/jobs/oa_planner.py", "src/office/jobs/oa_tick.py", "src/office/jobs/runlog.py",
           "scripts/oa_status.py", "scripts/eval_vs_market.py"])


def _files():
    for a in ACTIVE:
        p = ROOT / a
        yield from ([p] if p.is_file() else sorted(p.rglob("*.py")))


def test_active_code_never_names_a_retired_table():
    pat = re.compile(r"\b(from|join|into|update|table)\s+(public\.)?(" + "|".join(RETIRED) + r")\b", re.I)
    bad = [f"{f.relative_to(ROOT)}: {m.group(0)}" for f in _files() for m in pat.finditer(f.read_text(encoding="utf-8"))]
    assert bad == []


@pytest.mark.skipif(not os.environ.get("SUPABASE_DB_URL"), reason="no database configured")
def test_retired_tables_are_not_in_public():
    from office.core.db import connect
    with connect() as c:
        left = [r[0] for r in c.execute("select table_name from information_schema.tables where table_schema='public'"
                                        " and table_name = any(%s)", (RETIRED,))]
        assert left == []
