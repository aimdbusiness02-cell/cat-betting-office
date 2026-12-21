"""Pure parser for the NBA CDN schedule (scheduleLeagueV2_1.json). No I/O.

Verified on real data (2026-12-21): leagueSchedule.{seasonYear,gameDates[].games[]}; game keys include
gameId, gameStatus (1 scheduled, 2 live, 3 final), gameDateTimeUTC, gameDateEst, isNeutral,
postponedStatus, homeTeam, awayTeam.
NOT yet verified: the inner keys of homeTeam/awayTeam (teamId, score are assumed from the
library's documentation). Anything unexpected goes to `problems` with the keys that WERE present."""
from __future__ import annotations

import re

STATUS = {1: "scheduled", 2: "live", 3: "final"}
# 002 regular season, 004 playoffs, 005 play-in, 006 NBA Cup final. 001 preseason / 003 all-star excluded.
KEEP_PREFIXES = {"002", "004", "005", "006"}


def parse_schedule(data: dict, known_team_ids: set[str]) -> tuple[list[dict], list[str], dict]:
    ls = data["leagueSchedule"]
    season = str(ls.get("seasonYear", ""))
    problems: list[str] = []
    if not re.fullmatch(r"\d{4}-\d{2}", season):
        problems.append(f"unexpected seasonYear {season!r}")
    games: list[dict] = []
    skipped = {"excluded_type": 0, "tbd_team": 0}
    for gd in ls["gameDates"]:
        for g in gd["games"]:
            gid = str(g["gameId"])
            if gid[:3] not in KEEP_PREFIXES:
                skipped["excluded_type"] += 1
                continue
            ids = []
            for side in ("homeTeam", "awayTeam"):
                t = g.get(side) or {}
                tid = t.get("teamId")
                if tid is None:
                    problems.append(f"{gid}: {side} has no teamId (keys: {sorted(t)})")
                    break
                ids.append(str(tid))
            if len(ids) != 2:
                continue
            if "0" in ids:
                skipped["tbd_team"] += 1      # playoff slot with teams not decided yet
                continue
            if not set(ids) <= known_team_ids:
                problems.append(f"{gid}: unknown team id in {ids}")
                continue
            status = STATUS.get(g.get("gameStatus"))
            if status is None:
                problems.append(f"{gid}: unknown gameStatus {g.get('gameStatus')!r}")
                continue
            if g.get("postponedStatus") not in (None, "", "N"):
                status = "postponed"
            final = status == "final"
            games.append({
                "game_id": gid, "season": season, "game_date_et": str(g["gameDateEst"])[:10],
                "tipoff_utc": g["gameDateTimeUTC"], "home_team_id": ids[0], "away_team_id": ids[1],
                "status": status, "neutral_site": bool(g.get("isNeutral")),
                "home_score": g["homeTeam"].get("score") if final else None,
                "away_score": g["awayTeam"].get("score") if final else None,
            })
    return games, problems, skipped
