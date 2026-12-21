"""Offline: print one scheduled event from the saved TheRundown file in compact form. No API calls."""
import glob
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
path = sorted(glob.glob(str(root / "data" / "raw" / "rundown_A_*.json")))[-1]
data = json.loads(Path(path).read_text(encoding="utf-8"))
print("file:", Path(path).name)
print("top-level keys:", list(data.keys()) if isinstance(data, dict) else type(data))
events = data["events"]
ev = next(e for e in events if e.get("markets"))
print("\nevent keys:", sorted(ev.keys()))
for k in ("event_id", "event_date", "sport_id"):
    print(f"  {k}: {ev.get(k)}")
print("  score:", json.dumps(ev.get("score"), default=str)[:300])
print("  teams:", json.dumps(ev.get("teams"), default=str)[:700])
print("  teams_normalized:", json.dumps(ev.get("teams_normalized"), default=str)[:500])
print("\nmarkets:")
for m in ev["markets"]:
    print(f"- market_id={m['market_id']} name={m['name']!r} period_id={m['period_id']}")
    for p in m["participants"]:
        print(f"    participant id={p['id']} type={p['type']} name={p['name']!r}")
        for ln in p["lines"]:
            books = {b: (v.get("price"), v.get("is_main_line")) for b, v in ln["prices"].items()}
            print(f"       line value={ln.get('value')!r} prices(book:(price,main))={books}")
