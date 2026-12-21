"""Pure parser: NBA live box score (the 'game' dict) -> two game_team_stats rows. No I/O.

Verified on a runner: game.homeTeam.statistics has points, fieldGoalsAttempted, freeThrowsAttempted,
reboundsOffensive, turnovers. teamId inside homeTeam/awayTeam is ASSUMED (checked at first cloud run);
we never rely on home/away order alone: team ids must match our game row or the game is reported."""
from __future__ import annotations

from .gamelog import poss_est

FIELDS = {"pts": "points", "fga": "fieldGoalsAttempted", "fta": "freeThrowsAttempted",
          "oreb": "reboundsOffensive", "tov": "turnovers"}


def parse_boxscore(box: dict, game: dict) -> tuple[list[dict], list[str]]:
    """game: our row with game_id, home_team_id, away_team_id, home_score, away_score."""
    gid = game["game_id"]
    if box.get("gameStatus") != 3:
        return [], [f"{gid}: box score not final (gameStatus={box.get('gameStatus')!r})"]
    teams = {}
    for side in ("homeTeam", "awayTeam"):
        t = box.get(side) or {}
        tid = t.get("teamId")
        st = t.get("statistics") or {}
        if tid is None:
            return [], [f"{gid}: {side} has no teamId (keys: {sorted(t)})"]
        missing = [v for v in FIELDS.values() if st.get(v) is None]
        if missing:
            return [], [f"{gid}: {side} missing {missing}"]
        teams[str(tid)] = {k: int(st[v]) for k, v in FIELDS.items()}
    if set(teams) != {game["home_team_id"], game["away_team_id"]}:
        return [], [f"{gid}: box score teams {sorted(teams)} do not match game "
                    f"{game['home_team_id']}/{game['away_team_id']}"]
    h, a = teams[game["home_team_id"]], teams[game["away_team_id"]]
    problems = []
    if game.get("home_score") is not None and (h["pts"], a["pts"]) != (game["home_score"], game["away_score"]):
        return [], [f"{gid}: box points {h['pts']}-{a['pts']} differ from stored score "
                    f"{game['home_score']}-{game['away_score']}"]
    p = round(poss_est(h, a), 2)
    rows = [{"game_id": gid, "team_id": tid, **s, "poss_est": p, "source": "nba_live_boxscore"}
            for tid, s in teams.items()]
    return rows, problems
