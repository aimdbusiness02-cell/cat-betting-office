"""Logic tests on synthetic fixtures (test input only, never stored).
NOTE: homeTeam/awayTeam inner keys (teamId, score) in the schedule fixture are ASSUMED, not yet seen in real
data; the first cloud run of schedule_sync verifies them."""
import datetime as dt

import pytest

from office.sports.nba.injuries import diff_observations, parse_injuries
from office.sports.nba.linking import choose_game
from office.sports.nba.schedule import parse_schedule
from office.sports.nba.teams_match import build_index, lookup, mascot

TEAMS = [("1", "Brooklyn Nets"), ("2", "Washington Wizards"), ("3", "Charlotte Hornets"),
         ("4", "Portland Trail Blazers"), ("5", "Los Angeles Clippers")]


def test_mascot_matching():
    idx = build_index(TEAMS)
    assert lookup(idx, "Brooklyn Nets") == "1" and lookup(idx, "Charlotte Hornets") == "3"
    assert lookup(idx, "LA Clippers") == "5" and lookup(idx, "Portland Trail Blazers") == "4"
    assert lookup(idx, "Nonexistent Team") is None and mascot("") == ""
    with pytest.raises(ValueError):
        build_index([("1", "A Hawks"), ("2", "B Hawks")])


def game(gid, status, home, away, tip="2026-12-21T00:00:00Z", **kw):
    g = {"gameId": gid, "gameStatus": status, "gameDateTimeUTC": tip, "gameDateEst": "2026-12-20T00:00:00Z",
         "postponedStatus": "N", "isNeutral": False,
         "homeTeam": {"teamId": home, "score": 100}, "awayTeam": {"teamId": away, "score": 90}}
    g.update(kw)
    return g


def sched(*games):
    return {"leagueSchedule": {"seasonYear": "2026-27", "gameDates": [{"gameDate": "x", "games": list(games)}]}}


def test_schedule_filters_types_and_maps_fields():
    data = sched(game("0022600001", 1, 1, 2), game("0012600001", 1, 1, 2),      # preseason excluded
                 game("0022600002", 3, 2, 1), game("0022600003", 1, 0, 0),      # TBD teams
                 game("0062600001", 1, 1, 2, isNeutral=True))
    games, problems, skipped = parse_schedule(data, {"1", "2"})
    assert problems == [] and skipped == {"excluded_type": 1, "tbd_team": 1}
    by = {g["game_id"]: g for g in games}
    assert set(by) == {"0022600001", "0022600002", "0062600001"}
    assert by["0022600001"]["status"] == "scheduled" and by["0022600001"]["home_score"] is None
    assert by["0022600002"]["status"] == "final" and by["0022600002"]["home_score"] == 100
    assert by["0062600001"]["neutral_site"] is True
    assert by["0022600001"]["game_date_et"] == "2026-12-20" and by["0022600001"]["season"] == "2026-27"


def test_schedule_reports_unexpected_shapes_instead_of_guessing():
    bad = game("0022600009", 1, 1, 2)
    bad["homeTeam"] = {"tricode": "BKN"}                       # no teamId
    games, problems, _ = parse_schedule(sched(bad, game("0022600010", 9, 1, 2),
                                              game("0022600011", 1, 1, 99)), {"1", "2"})
    assert games == [] and len(problems) == 3
    assert "tricode" in problems[0] and "gameStatus" in problems[1] and "unknown team" in problems[2]


def test_postponed_status():
    g = game("0022600012", 1, 1, 2, postponedStatus="Y")
    assert parse_schedule(sched(g), {"1", "2"})[0][0]["status"] == "postponed"


T0 = dt.datetime(2026, 12, 21, 0, 0, tzinfo=dt.timezone.utc)


def g_(gid, h, a, neutral=False, hours=0):
    return dict(game_id=gid, home_team_id=h, away_team_id=a, neutral_site=neutral,
                tipoff_utc=T0 + dt.timedelta(hours=hours))


def test_linking_rules():
    assert choose_game("1", "2", T0, [g_("A", "1", "2")]) == "A"
    assert choose_game("1", "2", T0, [g_("A", "2", "1")]) is None                 # swapped, not neutral
    assert choose_game("1", "2", T0, [g_("A", "2", "1", neutral=True)]) == "A"    # swapped, neutral ok
    assert choose_game("1", "2", T0, [g_("A", "1", "2", hours=9)]) is None        # outside 6 h window
    assert choose_game("1", "2", T0, [g_("A", "1", "2"), g_("B", "1", "2", hours=3)]) is None  # ambiguous
    assert choose_game("1", "2", T0, []) is None


def test_injury_parse_and_change_detection():
    idx = build_index(TEAMS)
    data = {"injuries": [{"displayName": "Brooklyn Nets", "injuries": [
        {"status": "Out", "type": {"x": 1}, "details": {"y": 2}, "date": "2026-12-19T21:43Z",
         "athlete": {"displayName": "A Player"}, "longComment": "free text must not be stored"},
        {"status": "Day-To-Day", "athlete": {"displayName": "B Player"}}]},
        {"displayName": "Mystery Team", "injuries": []}]}
    rows, problems = parse_injuries(data, idx)
    assert len(rows) == 2 and len(problems) == 1 and "Mystery" in problems[0]
    assert all("free text" not in (r["note"] or "") for r in rows)
    latest = {("1", "A Player"): (rows[0]["status"], rows[0]["note"]),     # unchanged
              ("1", "B Player"): ("Out", None),                             # status changed
              ("1", "C Player"): ("Out", "n")}                              # vanished -> Removed
    out = diff_observations(rows, latest)
    assert {(o["player_name"], o["status"]) for o in out} == {("B Player", "Day-To-Day"), ("C Player", "Removed")}
    assert diff_observations([], {("1", "C Player"): ("Removed", None)}) == []   # already removed, no repeat
