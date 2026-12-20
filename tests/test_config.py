from office.core import config


def test_limits_load_and_have_caps():
    lim = config.limits()
    assert lim["odds"]["therundown"]["our_daily_cap_points"] <= lim["odds"]["therundown"]["daily_points"]
    assert lim["odds"]["therundown"]["our_monthly_cap_points"] <= lim["odds"]["therundown"]["monthly_points"]
    assert lim["odds"]["the_odds_api"]["our_monthly_cap_credits"] <= lim["odds"]["the_odds_api"]["monthly_credits"]
    assert 0 < lim["llm"]["safety_margin"] <= 1


def test_nba_config_markets():
    assert config.sport("nba")["markets"] == ["h2h", "spreads", "totals"]
