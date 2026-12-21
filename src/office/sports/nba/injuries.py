"""Pure parser + change detection for ESPN injuries. Free-text commentary is NOT stored."""
from __future__ import annotations

import json

from .teams_match import lookup


def parse_injuries(data: dict, index: dict[str, str]) -> tuple[list[dict], list[str]]:
    rows, problems = [], []
    for t in data.get("injuries", []):
        tid = lookup(index, t.get("displayName", ""))
        if tid is None:
            problems.append(f"team not matched: {t.get('displayName')!r}")
            continue
        for i in t.get("injuries", []):
            name = ((i.get("athlete") or {}).get("displayName") or "").strip()
            if not name or not i.get("status"):
                problems.append(f"{t.get('displayName')}: injury entry without player or status")
                continue
            note = json.dumps({"type": i.get("type"), "details": i.get("details"), "date": i.get("date")},
                              sort_keys=True, default=str)[:500]
            rows.append({"team_id": tid, "player_name": name, "status": i["status"], "note": note})
    return rows, problems


def diff_observations(new_rows: list[dict], latest: dict[tuple[str, str], tuple[str, str]]) -> list[dict]:
    """latest: (team_id, player) -> (status, note) of the most recent stored observation.
    Returns rows to insert: changed or new entries, plus a 'Removed' row for players that vanished from
    the list (so the injury state at any past time = latest observation at or before that time)."""
    out, seen = [], set()
    for r in new_rows:
        key = (r["team_id"], r["player_name"])
        seen.add(key)
        if latest.get(key) != (r["status"], r["note"]):
            out.append(r)
    for (team_id, player), (status, _note) in latest.items():
        if (team_id, player) not in seen and status != "Removed":
            out.append({"team_id": team_id, "player_name": player, "status": "Removed", "note": None})
    return out
