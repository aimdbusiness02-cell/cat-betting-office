"""Logic tests. The fixture copies the STRUCTURE of a real TheRundown event (WSH@BKN, 2026-12-20);
it is synthetic test input, never stored."""
import pytest

from office.sports.nba.odds_parse import american_to_decimal, match_team, parse_events

TEAMS = [("1", "Brooklyn Nets"), ("2", "Washington Wizards"), ("3", "Charlotte Hornets"),
         ("4", "Portland Trail Blazers")]
AFF = {19: "draftkings", 22: "betmgm", 23: "fanduel"}


def pr(price, main=True):
    return {"price": price, "is_main_line": main, "updated_at": "2026-12-20T07:04:09Z"}


def event(markets):
    return {"event_id": "e1", "event_date": "2026-12-20T20:00:00Z",
            "score": {"event_status": "STATUS_SCHEDULED"},
            "teams": [{"team_id": 15, "name": "Washington", "mascot": "Wizards", "is_away": True, "is_home": False},
                      {"team_id": 2, "name": "Brooklyn", "mascot": "Nets", "is_away": False, "is_home": True}],
            "markets": markets}


MARKETS = [
    {"market_id": 1, "period_id": 0, "name": "moneyline", "participants": [
        {"id": 2, "type": "TYPE_TEAM", "name": "Brooklyn Nets",
         "lines": [{"value": None, "prices": {"23": pr(-142), "19": pr(-148), "22": pr(-160)}}]},
        {"id": 15, "type": "TYPE_TEAM", "name": "Washington Wizards",
         "lines": [{"value": None, "prices": {"19": pr(125), "22": pr(130), "23": pr(120)}}]}]},
    {"market_id": 2, "period_id": 0, "name": "handicap", "participants": [
        {"id": 2, "type": "TYPE_TEAM", "name": "Brooklyn Nets",
         "lines": [{"value": "-3.5", "prices": {"23": pr(-106)}}]},
        {"id": 15, "type": "TYPE_TEAM", "name": "Washington Wizards",
         "lines": [{"value": "+3.5", "prices": {"23": pr(-114)}}]}]},
    {"market_id": 3, "period_id": 0, "name": "totals", "participants": [
        {"id": 9, "type": "TYPE_RESULT", "name": "Over",
         "lines": [{"value": "223.5", "prices": {"23": pr(-110), "22": pr(-112)}}]},
        {"id": 10, "type": "TYPE_RESULT", "name": "Under",
         "lines": [{"value": "223.5", "prices": {"23": pr(-110), "22": pr(-105)}}]}]},
]


def get(lines, book, market, side):
    return next(l for l in lines if (l["book"], l["market"], l["side"]) == (book, market, side))


def test_decimal_conversion_hand_calc():
    assert american_to_decimal(125) == 2.25
    assert american_to_decimal(-110) == 1.9091
    assert american_to_decimal(-142) == 1.7042
    assert american_to_decimal(100) == 2.0 and american_to_decimal(-100) == 2.0
    with pytest.raises(ValueError):
        american_to_decimal(50)


def test_team_match_uses_whole_trailing_words():
    assert match_team("Nets", TEAMS) == "1"          # must not match 'Hornets'
    assert match_team("Trail Blazers", TEAMS) == "4"
    assert match_team("Trailblazers", TEAMS) == "4"   # provider spelling
    assert match_team("Knicks", TEAMS) is None and match_team("", TEAMS) is None


def test_sides_lines_and_books_mapped_correctly():
    evs, lines, problems, st = parse_events([event(MARKETS)], TEAMS, AFF)
    assert problems == [] and evs[0]["home_team_id"] == "1" and evs[0]["away_team_id"] == "2"
    assert get(lines, "fanduel", "h2h", "home")["price_american"] == -142
    assert get(lines, "fanduel", "h2h", "away")["price_american"] == 120
    assert get(lines, "fanduel", "spreads", "home")["line"] == -3.5
    assert get(lines, "fanduel", "spreads", "away")["line"] == 3.5
    assert get(lines, "betmgm", "totals", "over")["price_american"] == -112
    assert get(lines, "betmgm", "totals", "under")["line"] == 223.5
    assert get(lines, "draftkings", "h2h", "away")["line"] is None
    assert st["prices_kept"] == len(lines) == 6 + 2 + 4


def test_non_main_lines_and_bad_prices_never_kept():
    m = [{"market_id": 1, "period_id": 0, "participants": [
        {"id": 2, "name": "x", "lines": [{"value": None, "prices": {"23": pr(-142, main=False), "19": pr(50)}}]}]}]
    _, lines, problems, st = parse_events([event(m)], TEAMS, AFF)
    assert lines == [] and st["non_main_skipped"] == 1 and any("bad price" in p for p in problems)


def test_event_without_markets_and_unmatched_team():
    evs, lines, problems, st = parse_events([event([])], TEAMS, AFF)
    assert len(evs) == 1 and lines == [] and st["events_with_markets"] == 0
    e = event([])
    e["teams"][0]["mascot"] = "Unknownies"
    evs, _, problems, _ = parse_events([e], TEAMS, AFF)
    assert evs[0]["away_team_id"] is None and any("not matched" in p for p in problems)


def test_other_periods_ignored():
    m = [dict(MARKETS[0], period_id=1)]
    assert parse_events([event(m)], TEAMS, AFF)[1] == []
