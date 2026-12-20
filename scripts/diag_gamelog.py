"""Show the raw LeagueGameLog rows for games the parser could not classify. Read-only, no DB writes."""
import sys

from office.sports.nba.backfill import fetch_rows
from office.sports.nba.gamelog import parse_game_log

season = sys.argv[1] if len(sys.argv) > 1 else "2025-26"
rows = fetch_rows(season)
_, _, problems = parse_game_log(rows, season)
ids = {p.split(":")[0] for p in problems}
print(f"{season}: {len(ids)} problem games")
for r in sorted((r for r in rows if str(r["GAME_ID"]) in ids), key=lambda r: (r["GAME_ID"], r["TEAM_ID"])):
    print(r["GAME_ID"], r["GAME_DATE"], r["TEAM_ABBREVIATION"], repr(r["MATCHUP"]), r["WL"], r["PTS"])
