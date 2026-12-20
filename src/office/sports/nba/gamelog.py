"""Pure parsing of stats.nba.com LeagueGameLog rows into games + team stat rows. No I/O."""
from __future__ import annotations

from collections import defaultdict


def poss_est(team: dict, opp: dict) -> float:
    """Estimated possessions in a game (Dean Oliver style), averaged over both teams.

    per team: FGA + 0.44*FTA - OREB + TOV   (units: possessions)
    game estimate: mean of the two teams' values.
    """
    def one(t: dict) -> float:
        return t["fga"] + 0.44 * t["fta"] - t["oreb"] + t["tov"]
    return 0.5 * (one(team) + one(opp))


def parse_game_log(rows: list[dict], season: str) -> tuple[list[dict], list[dict], list[str]]:
    """rows: LeagueGameLog records (team level). Returns (games, team_stats, problems).

    Home team = MATCHUP contains ' vs. ', away = ' @ '. If both rows have the same marker the game
    is neutral-site (neutral_site=True; home/away then arbitrary). Games without exactly two rows
    are dropped and listed in problems.
    """
    by_game: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_game[str(r["GAME_ID"])].append(r)

    games, stats, problems = [], [], []
    for gid, rs in by_game.items():
        if len(rs) != 2:
            problems.append(f"{gid}: {len(rs)} rows (expected 2)")
            continue
        home = [r for r in rs if " vs. " in r["MATCHUP"]]
        away = [r for r in rs if " @ " in r["MATCHUP"]]
        if len(home) == 1 and len(away) == 1:
            h, a, neutral = home[0], away[0], False
        elif len(home) == 2 or len(away) == 2:
            # Both rows say '@' (or both 'vs.'): the feed names no home team = neutral-site game.
            # Order by team id so the pick is deterministic; the flag tells the model to ignore it.
            h, a = sorted(rs, key=lambda r: int(r["TEAM_ID"]))
            neutral = True
        else:
            problems.append(f"{gid}: cannot identify home/away from MATCHUP")
            continue
        need = ("PTS", "FGA", "FTA", "OREB", "TOV")
        if any(r.get(k) is None for r in (h, a) for k in need):
            problems.append(f"{gid}: missing box-score field")
            continue
        games.append({
            "game_id": gid, "season": season, "game_date_et": h["GAME_DATE"],
            "home_team_id": str(h["TEAM_ID"]), "away_team_id": str(a["TEAM_ID"]),
            "status": "final", "neutral_site": neutral, "home_score": int(h["PTS"]), "away_score": int(a["PTS"]),
        })
        norm = {id(r): {"pts": int(r["PTS"]), "fga": int(r["FGA"]), "fta": int(r["FTA"]),
                        "oreb": int(r["OREB"]), "tov": int(r["TOV"])} for r in (h, a)}
        p = poss_est(norm[id(h)], norm[id(a)])
        for r in (h, a):
            stats.append({"game_id": gid, "team_id": str(r["TEAM_ID"]), **norm[id(r)],
                          "poss_est": round(p, 2), "source": "stats.nba.com"})
    return games, stats, problems
