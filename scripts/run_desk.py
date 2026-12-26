"""The desk, end to end, on demand: meetings for the games in a snapshot (real free LLMs, results stored), then the
approved-meeting bettor. Without --place it only holds the meetings and says what the bettor WOULD do (nothing is bet).

    python scripts\\run_desk.py                      newest snapshot, up to --limit games (default 12)
    python scripts\\run_desk.py --snapshot 32 --limit 3
    add --place to let bettor_sides place paper bets (risk officer applies); --team NAME to filter

Games that already have a finished meeting for this snapshot are skipped, so re-running costs no quota."""
import argparse
import datetime as dt
import pathlib
import sys

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from office.betting import kelly, sides  # noqa: E402
from office.core.config import ROOT, load_env  # noqa: E402
from office.core.db import connect  # noqa: E402
from office.llm.gateway import Gateway  # noqa: E402
from office.llm.store import PgStore  # noqa: E402
from office.research import fact_store  # noqa: E402
from office.research.meeting import run_meeting  # noqa: E402
from office.research.meeting_store import PgSink  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--snapshot", type=int)
ap.add_argument("--team")
ap.add_argument("--limit", type=int, default=12)
ap.add_argument("--place", action="store_true")
a = ap.parse_args()
load_env()
mcfg = yaml.safe_load((ROOT / "config" / "meeting.yaml").read_text(encoding="utf-8"))
ocfg = yaml.safe_load((ROOT / "config" / "oddsapi.yaml").read_text(encoding="utf-8"))
bank = yaml.safe_load((ROOT / "config" / "bankroll.yaml").read_text(encoding="utf-8"))
now = dt.datetime.now(dt.timezone.utc)
with connect(autocommit=True) as c:
    sid = a.snapshot or c.execute("select max(snapshot_id) from oa_snapshots").fetchone()[0]
    snap_at = c.execute("select fetched_at from oa_snapshots where snapshot_id=%s", (sid,)).fetchone()
    if snap_at is None:
        sys.exit(f"no snapshot {sid}")
    print(f"snapshot #{sid} taken {snap_at[0]:%Y-%m-%d %H:%M}Z ({(now - snap_at[0]).total_seconds() / 60:.0f} min ago)")
    sheets = [r["sheet"] for r in fact_store.build_for_snapshot(c, sid, store=False)]
    live = {r[0] for r in c.execute("select event_id from oa_events where commence_time >= %s",
                                    (now + dt.timedelta(minutes=ocfg["sides"]["min_minutes_to_tip"]),)).fetchall()}
    done = {r[0] for r in c.execute("select event_id from meetings where snapshot_id=%s and finished_at is not null", (sid,)).fetchall()}
    todo = [s for s in sheets if s["game"]["event_id"] in live and s["game"]["event_id"] not in done]
    if a.team:
        todo = [s for s in todo if a.team.lower() in (s["game"]["home"] + s["game"]["away"]).lower()]
    print(f"games in snapshot: {len(sheets)} | not started: {sum(s['game']['event_id'] in live for s in sheets)} | "
          f"already met: {len(done)} | meetings to hold now: {min(len(todo), a.limit)}")
    gw = Gateway(PgStore(c))
    for sheet in todo[:a.limit]:
        res = run_meeting(gw, sheet, mcfg, PgSink(c), priority=1)
        g = sheet["game"]
        print(f"  {g['away']} @ {g['home']}: {res['outcome'].upper()}  calls={res['calls']}  {res['explanation'][:150]}")
    with c.transaction():
        rules = kelly.rules_from_config(bank)
        if a.place:
            print("bettor_sides:", sides.run(c, now, ocfg["sides"], ocfg["settle"], rules, float(bank["starting_bankroll"]),
                                              risk_cfg=ocfg.get("risk")))
        else:
            n = c.execute("select count(*) from meetings where snapshot_id=%s and outcome='approved'", (sid,)).fetchone()[0]
            print(f"approved meetings for this snapshot: {n}. Nothing bet (add --place to let bettor_sides act).")
