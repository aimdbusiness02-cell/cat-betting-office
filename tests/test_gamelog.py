"""Logic tests on a tiny hand-made fixture (synthetic, for code correctness only, never stored)."""
from office.sports.nba.gamelog import parse_game_log, poss_est


def row(gid, team, matchup, pts, fga, fta, oreb, tov):
    return {"GAME_ID": gid, "TEAM_ID": team, "MATCHUP": matchup, "GAME_DATE": "2025-01-15",
            "PTS": pts, "FGA": fga, "FTA": fta, "OREB": oreb, "TOV": tov}


def test_poss_est_hand_calc():
    a = dict(fga=90, fta=20, oreb=10, tov=12)   # 90 + 8.8 - 10 + 12 = 100.8
    b = dict(fga=88, fta=25, oreb=9, tov=13)    # 88 + 11 - 9 + 13 = 103.0
    assert abs(poss_est(a, b) - 101.9) < 1e-9
    assert poss_est(a, b) == poss_est(b, a)


def test_parse_pairs_home_away_and_scores():
    rows = [row("001", 1, "AAA vs. BBB", 110, 90, 20, 10, 12),
            row("001", 2, "BBB @ AAA", 105, 88, 25, 9, 13)]
    games, stats, problems = parse_game_log(rows, "2024-25")
    assert problems == [] and len(games) == 1 and len(stats) == 2
    g = games[0]
    assert (g["home_team_id"], g["away_team_id"], g["home_score"], g["away_score"]) == ("1", "2", 110, 105)
    assert stats[0]["poss_est"] == stats[1]["poss_est"]


def test_parse_drops_games_without_two_rows():
    rows = [row("002", 1, "AAA vs. BBB", 100, 80, 10, 5, 10)]   # only one row
    games, stats, problems = parse_game_log(rows, "2024-25")
    assert games == [] and stats == [] and len(problems) == 1


def test_neutral_site_game_kept_and_flagged():
    rows = [row("003", 2, "BBB @ AAA", 90, 80, 10, 5, 10),
            row("003", 1, "AAA @ BBB", 100, 80, 10, 5, 10)]      # both '@': no home team named
    games, stats, problems = parse_game_log(rows, "2024-25")
    assert problems == [] and len(games) == 1 and len(stats) == 2
    assert games[0]["neutral_site"] is True and games[0]["home_team_id"] == "1"   # deterministic by id


def test_normal_game_not_flagged_neutral():
    rows = [row("004", 1, "AAA vs. BBB", 110, 90, 20, 10, 12),
            row("004", 2, "BBB @ AAA", 105, 88, 25, 9, 13)]
    assert parse_game_log(rows, "2024-25")[0][0]["neutral_site"] is False
