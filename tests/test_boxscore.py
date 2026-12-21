"""Synthetic fixture (test input only). teamId key is assumed; verified at the first cloud run."""
from office.sports.nba.boxscore import parse_boxscore

GAME = dict(game_id="0022600500", home_team_id="1", away_team_id="2", home_score=110, away_score=105)


def side(tid, pts, fga, fta, oreb, tov):
    return {"teamId": tid, "statistics": {"points": pts, "fieldGoalsAttempted": fga, "freeThrowsAttempted": fta,
                                          "reboundsOffensive": oreb, "turnovers": tov}}


def box(**kw):
    b = {"gameStatus": 3, "homeTeam": side(1, 110, 90, 20, 10, 12), "awayTeam": side(2, 105, 88, 25, 9, 13)}
    b.update(kw)
    return b


def test_parse_ok_and_possessions():
    rows, problems = parse_boxscore(box(), GAME)
    assert problems == [] and len(rows) == 2
    assert {r["team_id"] for r in rows} == {"1", "2"} and rows[0]["poss_est"] == 101.9
    assert all(r["source"] == "nba_live_boxscore" for r in rows)


def test_orientation_follows_team_ids_not_order():
    rows, problems = parse_boxscore(box(homeTeam=side(2, 105, 88, 25, 9, 13), awayTeam=side(1, 110, 90, 20, 10, 12)), GAME)
    assert problems == [] and {r["team_id"]: r["pts"] for r in rows} == {"1": 110, "2": 105}


def test_rejects_instead_of_guessing():
    assert "not final" in parse_boxscore(box(gameStatus=2), GAME)[1][0]
    assert "teamId" in parse_boxscore(box(homeTeam={"statistics": {}}), GAME)[1][0]
    assert "do not match" in parse_boxscore(box(homeTeam=side(9, 1, 1, 1, 1, 1)), GAME)[1][0]
    bad = box(homeTeam=side(1, 110, None, 20, 10, 12))
    assert "missing" in parse_boxscore(bad, GAME)[1][0]
    assert "differ from stored score" in parse_boxscore(box(), dict(GAME, home_score=99))[1][0]
