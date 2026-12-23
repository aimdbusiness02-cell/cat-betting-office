import datetime as dt
import math

import numpy as np
import pytest

from office.model.strength import (GameRow, expected_margin, fit, margin_se, moneyline_probs, spread_probs)

D0 = dt.date(2025, 10, 20)


def simulate(n_games=1230, n_teams=30, beta=2.5, sigma=12.0, seed=1):
    rng = np.random.default_rng(seed)
    teams = [str(i) for i in range(n_teams)]
    theta = rng.normal(0, 4, n_teams)
    theta -= theta.mean()
    games = []
    for k in range(n_games):
        h, a = rng.choice(n_teams, 2, replace=False)
        games.append(GameRow(str(k), D0 + dt.timedelta(days=k // 8), teams[h], teams[a], False,
                             beta + theta[h] - theta[a] + rng.normal(0, sigma)))
    return teams, theta, games


def test_recovers_known_strengths_and_home_advantage():
    teams, theta, games = simulate()
    m = fit(games, as_of=dt.date(2026, 6, 1), lam=10, halflife_days=1e6)
    est = np.array([m.theta[m.teams.index(t)] for t in teams])
    assert np.corrcoef(est, theta)[0, 1] > 0.85
    assert abs(m.beta - 2.5) < 1.0
    assert abs(float(est.mean())) < 1e-6            # ridge pins the average strength at zero


def test_sign_convention_and_neutral_site():
    games = [GameRow(str(i), D0 + dt.timedelta(days=i), "A" if i % 2 else "B", "B" if i % 2 else "A", False,
                     (10.0 if i % 2 else -10.0)) for i in range(40)]      # A always beats B by 10 (home or away)
    m = fit(games, as_of=D0 + dt.timedelta(days=60), lam=1, halflife_days=1e6)
    assert expected_margin(m, "A", "B", False) > 0      # strong team at home: home wins
    assert expected_margin(m, "B", "A", False) < 0      # strong team away: home loses
    # neutral site: no home term, and swapping the labels flips the sign exactly
    assert expected_margin(m, "A", "B", True) == pytest.approx(-expected_margin(m, "B", "A", True))
    assert expected_margin(m, "A", "B", False) - expected_margin(m, "A", "B", True) == pytest.approx(m.beta)


def test_no_leakage_games_on_or_after_as_of_change_nothing():
    _, _, games = simulate(n_games=400)
    cut = D0 + dt.timedelta(days=30)
    base = fit([g for g in games if g.date < cut], as_of=cut, lam=10, halflife_days=60)
    with_future = fit(games, as_of=cut, lam=10, halflife_days=60)      # extra games dated >= cut are present
    assert with_future.n_games == base.n_games
    for team in base.teams:                      # compare by team id (the team lists can differ in length)
        assert with_future.theta[with_future.teams.index(team)] == pytest.approx(base.theta[base.teams.index(team)])
    assert with_future.beta == pytest.approx(base.beta)
    # a game on the as_of date itself is also excluded
    same_day = [g for g in games if g.date == cut]
    assert same_day and all(g.date >= cut for g in same_day)


def test_recent_games_count_more():
    def games(prefix, start, a_margin):      # A and B alternate as home team, so strength is separable from home court
        out = []
        for i in range(20):
            a_home = i % 2 == 0
            out.append(GameRow(f"{prefix}{i}", D0 + dt.timedelta(days=start + i), "A" if a_home else "B",
                               "B" if a_home else "A", False, a_margin if a_home else -a_margin))
        return out
    old, new = games("o", 0, -10.0), games("n", 200, 10.0)      # A was bad early, good lately
    as_of = D0 + dt.timedelta(days=230)
    slow = fit(old + new, as_of=as_of, lam=1, halflife_days=1e6)
    fast = fit(old + new, as_of=as_of, lam=1, halflife_days=20)
    assert expected_margin(fast, "A", "B", True) > expected_margin(slow, "A", "B", True) + 3


def test_unseen_team_gets_zero_strength_and_bad_inputs_raise():
    _, _, games = simulate(n_games=300)
    m = fit(games, as_of=dt.date(2026, 6, 1), lam=10, halflife_days=90)
    assert expected_margin(m, "NEW1", "NEW2", True) == 0.0
    with pytest.raises(ValueError):
        fit(games, as_of=dt.date(2026, 6, 1), lam=0, halflife_days=90)
    with pytest.raises(ValueError):
        fit(games, as_of=D0, lam=10, halflife_days=90)          # nothing before the first game


def test_parameter_uncertainty_shrinks_with_more_data():
    _, _, g1 = simulate(n_games=300)
    _, _, g2 = simulate(n_games=1500)
    m1 = fit(g1, as_of=dt.date(2026, 9, 1), lam=10, halflife_days=1e6)
    m2 = fit(g2, as_of=dt.date(2026, 9, 1), lam=10, halflife_days=1e6)
    assert 0 < margin_se(m2, "0", "1", False, 12) < margin_se(m1, "0", "1", False, 12)


@pytest.mark.parametrize("mu,line", [(0, 0), (3, -3), (3, -3.5), (-4, 6), (7.2, -7)])
def test_spread_probabilities_sum_to_one(mu, line):
    w, p, l = spread_probs(mu, 12.0, line)
    assert w + p + l == pytest.approx(1.0) and min(w, p, l) >= 0


def test_spread_logic():
    # half-point lines never push; whole-point lines can
    assert spread_probs(3, 12, -3.5)[1] == 0.0 and spread_probs(3, 12, -3)[1] > 0
    # a bigger handicap on the home side is harder to cover
    assert spread_probs(3, 12, -6.5)[0] < spread_probs(3, 12, -3.5)[0] < spread_probs(3, 12, 0.5)[0]
    # mirror: a bet on the away side at +L is the home side's loss at -L
    mu, line = 4.0, -3.0
    hw, hp, hl = spread_probs(mu, 12, line)
    aw, ap, al = spread_probs(-mu, 12, -line)       # away view: margin flips sign, line flips sign
    assert (aw, ap, al) == pytest.approx((hl, hp, hw))
    # even teams, level line: both sides are about equal
    w, _, l = spread_probs(0, 12, 0.5)
    assert w > 0.5 > l and w + l == pytest.approx(1.0)


def test_moneyline_probabilities():
    h, a = moneyline_probs(0.0, 12.0)
    assert h == pytest.approx(0.5) and h + a == pytest.approx(1.0)
    h2, _ = moneyline_probs(6.0, 12.0)
    assert h2 > 0.65
    # a wider noise scale pulls probabilities toward 0.5
    assert moneyline_probs(6.0, 18.0)[0] < h2
    # known value: P(Z > -0.5) with continuity shift is close to the plain normal answer
    assert moneyline_probs(6.0, 12.0)[0] == pytest.approx(0.5 * (1 + math.erf(((6.0 - 0.0) / 12.0) / math.sqrt(2))), abs=0.02)
