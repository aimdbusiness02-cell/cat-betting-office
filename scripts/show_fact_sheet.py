"""Read-only: prints fact sheets in a readable form.
    python scripts\\show_fact_sheet.py                 newest stored sheets
    python scripts\\show_fact_sheet.py --snapshot 30   BUILD (not store) sheets as of snapshot #30, e.g. to test on old data
    add --json to see one raw sheet, --team Lakers to filter."""
import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from office.core.db import connect  # noqa: E402
from office.research import fact_sheet as fs  # noqa: E402
from office.research import fact_store  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--snapshot", type=int)
ap.add_argument("--team")
ap.add_argument("--json", action="store_true")
a = ap.parse_args()
with connect() as c:
    if a.snapshot:
        sheets = [r["sheet"] for r in fact_store.build_for_snapshot(c, a.snapshot, store=False)]
        print(f"(built in memory as of snapshot #{a.snapshot}; nothing stored)\n")
    else:
        rows = c.execute("select distinct on (event_id) sheet from fact_sheets order by event_id, built_at desc").fetchall()
        sheets = sorted((r[0] for r in rows), key=lambda s: s["game"]["tip_utc"])[-12:]
        if not sheets:
            sys.exit("no stored fact sheets yet (they are built at each odds snapshot)")
    if a.team:
        sheets = [s for s in sheets if a.team.lower() in (s["game"]["home"] + s["game"]["away"]).lower()]
    for s in sheets:
        print(json.dumps(s, indent=1) if a.json else fs.render(s))
        print()
    print(f"{len(sheets)} sheet(s). Citable keys per sheet: {len(fs.flatten(sheets[0])) if sheets else 0}")
