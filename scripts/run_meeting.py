"""Runs the desk meeting on REAL fact sheets with the REAL free LLMs, for a few games. Uses free-tier quota
(about 2 to 5 calls per game that gets past the first check). Prints every memo.

    python scripts\\run_meeting.py --snapshot 30 --team Lakers          build the sheet in memory from an old snapshot
    python scripts\\run_meeting.py --team Lakers                        use the newest stored sheet
    --probe-skeptic                                                      send a clearly labelled TEST memo to the real Skeptic (and, if it
                                                                        disagrees, the rebuttal step); 1 to 3 calls, nothing stored
    add --store to save the meeting and its notes in the database (default: print only), --limit N (default 1)"""
import argparse
import json
import pathlib
import sys

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from office.core.config import ROOT, load_env  # noqa: E402
from office.core.db import connect  # noqa: E402
from office.llm.gateway import Gateway  # noqa: E402
from office.llm.store import PgStore  # noqa: E402
from office.research import fact_sheet as fs  # noqa: E402
from office.research import fact_store  # noqa: E402
from office.research import memo  # noqa: E402
from office.research.meeting import MemorySink, run_meeting  # noqa: E402
from office.research.meeting_store import PgSink  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--snapshot", type=int)
ap.add_argument("--team")
ap.add_argument("--limit", type=int, default=1)
ap.add_argument("--store", action="store_true")
ap.add_argument("--probe-skeptic", action="store_true")
a = ap.parse_args()
load_env()
cfg = yaml.safe_load((ROOT / "config" / "meeting.yaml").read_text(encoding="utf-8"))
with connect(autocommit=True) as c:
    if a.snapshot:
        sheets = [r["sheet"] for r in fact_store.build_for_snapshot(c, a.snapshot, store=False)]
    else:
        rows = c.execute("select distinct on (event_id) sheet from fact_sheets order by event_id, built_at desc").fetchall()
        sheets = sorted((r[0] for r in rows), key=lambda s: s["game"]["tip_utc"])
    if a.team:
        sheets = [s for s in sheets if a.team.lower() in (s["game"]["home"] + s["game"]["away"]).lower()]
    if not sheets:
        sys.exit("no matching fact sheets")
    gw = Gateway(PgStore(c))
    if a.probe_skeptic:
        sheet = sheets[0]
        print(fs.render(sheet))
        test = {"lean": "home", "delta_home_pp": 2.0, "cited": ["market.moneyline.p_home"], "confidence": "low",
                "reasoning": "TEST MEMO written by the developer, not by an analyst: the market may be slightly low on the home side.",
                "blind_spots": ["no injury or lineup information"]}
        test, problems = memo.validate_analyst(test, sheet, cfg["small_integers_ok"])
        if problems:
            sys.exit("test memo is not valid for this sheet: " + "; ".join(problems))
        print("\nTEST analyst memo:", json.dumps(test))

        def call(role, build, validate, **kw):
            system, user = build
            res = gw.complete(role, system, user, department="research", priority=1,
                              max_tokens=cfg["memo_max_tokens"], temperature=0.2, **kw)
            obj, err = memo.parse_json(res.text)
            clean, probs = (None, [err]) if err else validate(obj)
            print(f"\n--- {role}  model={res.model_key}  valid={bool(clean)}")
            if probs:
                print("   problems:", "; ".join(probs))
                print("   raw:", (res.text or "")[:600])
            else:
                print("  ", json.dumps(clean, ensure_ascii=False))
            return clean
        sk = call("skeptic", memo.skeptic_prompt(sheet, test), lambda o: memo.validate_skeptic(o, sheet, cfg["small_integers_ok"]))
        if sk and sk["verdict"] == "disagree":
            call("analyst", memo.rebuttal_prompt(sheet, test, sk),
                 lambda o: memo.validate_rebuttal(o, test["delta_home_pp"], sheet, cfg["small_integers_ok"]))
        print("\nProbe done: nothing was stored and no bet was made.")
        sys.exit(0)
    for sheet in sheets[:a.limit]:
        sink = PgSink(c) if a.store else MemorySink()
        print("=" * 100)
        print(fs.render(sheet))
        res = run_meeting(gw, sheet, cfg, sink, priority=1)
        if not a.store:
            for n in sink.notes:
                print(f"\n--- {n['seq']}. {n['role']}  model={n.get('model_key')}  valid={n['valid']}")
                if n.get("problems"):
                    print("   problems:", "; ".join(n["problems"]))
                print("  ", json.dumps(n["content"], ensure_ascii=False)[:900])
        print(f"\nOUTCOME: {res['outcome'].upper()}   LLM calls used: {res['calls']}")
        print("decision:", json.dumps(res["decision"], ensure_ascii=False))
        print("note:", res["explanation"])
