import dataclasses
import datetime as dt

import numpy as np
import pytest

from office.model import walkforward as wf
from office.model.strength import GameRow

D0 = dt.date(2025, 10, 20)


def simulate(n_games=1500, n_teams=30, beta=2.5, sigma=12.0, seed=3):
    rng = np.random.default_rng(seed)
    teams = [str(i) for i in range(n_teams)]
    theta = rng.normal(0, 4, n_teams)
    games = []
    for k in range(n_games):
        h, a = rng.choice(n_teams, 2, replace=False)
        games.append(GameRow(str(k), D0 + dt.timedelta(days=k // 8), teams[h], teams[a], False,
                             float(round(beta + theta[h] - theta[a] + rng.normal(0, sigma)))))
    return games


def test_predictions_use_only_the_past():
    games = simulate()
    cut = D0 + dt.timedelta(days=100)
    base = wf.run(games, lam=10, halflife_days=120, start=D0, end=D0 + dt.timedelta(days=150), min_games=200)
    # rewrite the results of every game dated on or after the cut: earlier predictions must not move
    tampered = [dataclasses.replace(g, margin=-g.margin * 3 + 50) if g.date >= cut else g for g in games]
    again = wf.run(tampered, lam=10, halflife_days=120, start=D0, end=D0 + dt.timedelta(days=150), min_games=200)
    early = [p for p in base if p.date <= cut]
    early2 = [p for p in again if p.date <= cut]
    assert early and len(early) == len(early2)
    assert [p.mu for p in early] == pytest.approx([p.mu for p in early2])        # same predictions up to the cut
    assert [p.p_base for p in early] == pytest.approx([p.p_base for p in early2])
    # the game on the cut date itself is predicted without its own result
    assert next(p for p in base if p.date == cut).mu == pytest.approx(next(p for p in again if p.date == cut).mu)


def test_min_games_and_date_range_respected():
    games = simulate()
    preds = wf.run(games, lam=10, halflife_days=120, start=D0 + dt.timedelta(days=10), end=D0 + dt.timedelta(days=60),
                   min_games=200)
    assert preds and all(D0 + dt.timedelta(days=10) <= p.date <= D0 + dt.timedelta(days=60) for p in preds)
    # 200 games = 25 days of 8 games, so nothing before day 25
    assert min(p.date for p in preds) >= D0 + dt.timedelta(days=25)


def test_metrics_on_data_with_a_real_signal():
    games = simulate(n_games=2400)
    preds = wf.run(games, lam=10, halflife_days=1e6, start=D0 + dt.timedelta(days=100), end=D0 + dt.timedelta(days=400),
                   min_games=200)
    sigma = wf.rmse(preds)
    assert 11 < sigma < 13.5                                    # true noise is 12 (integer rounding adds a little)
    m = wf.metrics(preds, sigma)
    assert m["n"] == len(preds) > 1000
    assert m["log_loss_gain_vs_baseline"] > 0                    # the model beats "everyone wins at the home rate"
    rc = m["recalibration"]
    assert abs(rc["slope"] - 1) < 0.35 and abs(rc["intercept"]) < 0.25
    assert sum(b["n"] for b in m["bins"]) == m["n"]


def test_recalibration_recovers_a_known_slope():
    rng = np.random.default_rng(0)
    p_true = rng.uniform(0.2, 0.8, 20000)
    z = np.log(p_true / (1 - p_true))
    y = (rng.uniform(size=z.size) < 1 / (1 + np.exp(-1.5 * z))).astype(float)     # outcomes are more extreme than p
    rc = wf.recalibration(p_true, y)
    assert rc["slope"] == pytest.approx(1.5, abs=0.1)


def test_too_few_predictions_refuse_to_report():
    games = simulate(n_games=300)
    preds = wf.run(games, lam=10, halflife_days=120, start=D0 + dt.timedelta(days=30), end=D0 + dt.timedelta(days=31),
                   min_games=200)
    with pytest.raises(ValueError):
        wf.metrics(preds, 12.0)
