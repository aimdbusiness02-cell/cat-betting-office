import datetime as dt
from statistics import NormalDist

import numpy as np

from office.model import market_signals as ms
from office.sports.nba.market_csv import MarketGame

ND = NormalDist()


def test_implied_margin_and_sigma_roundtrip():
    sigma = 12.0
    assert abs(ms.implied_margin(0.5, sigma)) < 1e-9
    assert ms.implied_margin(0.8, sigma) > 0 > ms.implied_margin(0.2, sigma)
    rng = np.random.default_rng(1)
    m = rng.normal(0, 6, 4000)
    p = [ND.cdf(x / sigma) for x in m]
    assert abs(ms.sigma_from_market(p, m) - sigma) < 0.3


def _league(drop_team="T00", drop_from=60, drop_to=110, seed=3, days=200, n=10):
    rng = np.random.default_rng(seed)
    teams = [f"T{i:02d}" for i in range(n)]
    r = rng.normal(0, 3, n)
    games, d0 = [], dt.date(2023, 10, 20)
    k = 0
    for d in range(days):
        day = d0 + dt.timedelta(days=d)
        order = rng.permutation(n)
        for a, b in zip(order[::2], order[1::2]):
            ra = r[a] - (6 if teams[a] == drop_team and drop_from <= d < drop_to else 0)
            rb = r[b] - (6 if teams[b] == drop_team and drop_from <= d < drop_to else 0)
            m = ra - rb + 2.5
            p = min(max(ND.cdf(m / 12.0), 0.02), 0.98)   # the market reacts to the drop at once
            act = int(round(m + rng.normal(0, 11)))
            act = act or 1
            games.append(MarketGame(f"g{k}", day, "2023-24", teams[a], teams[b], 110 + max(act, 0), 110 - min(act, 0) if act < 0 else 110, p, 6, float(rng.integers(1, 6)), float(rng.integers(1, 6))))
            k += 1
    return games


def test_shock_turns_negative_and_persists_when_a_team_drops():
    games = _league()
    sigma = 12.0
    sh = ms.market_shocks(games, sigma=sigma, lam=10, halflife=60, min_games=40)
    vals = []
    for g in games:
        if g.game_id in sh and (g.home == "T00" or g.away == "T00") and 70 <= (g.date - dt.date(2023, 10, 20)).days < 90:
            vals.append(sh[g.game_id] * (1 if g.home == "T00" else -1))
    assert len(vals) >= 5 and np.mean(vals) < -1.5
    per = ms.shock_persistence(games, sh)
    assert per["r"] > 0.0 and per["n"] > 100


def test_placebo_is_noise_and_table_has_all_features():
    games = _league(drop_team="none", seed=5, days=400, n=20)
    sh = ms.market_shocks(games, sigma=12.0, lam=10, halflife=60, min_games=40)
    recs = ms.build_records(games, sh, cap=4, b2b_value=1.0, seed=7)
    assert recs
    # outcomes come from the same fair-odds model as the market, so no feature may matter
    rng = np.random.default_rng(9)
    for r in recs:
        r["y"] = int(rng.random() < r["p_market"])
    table = {t["name"]: t for t in ms.coef_table(recs, ms.FEATURES)}
    assert abs(table["placebo"]["t"]) < 3.5
    assert abs(table["shock"]["t"]) < 3.5
    assert set(ms.FEATURES) <= set(table)


def test_rest_features_and_counts():
    g = MarketGame("x", dt.date(2024, 1, 1), "2023-24", "A", "B", 100, 90, 0.5, 6, 1.0, 3.0)
    rd, bd = ms.rest_features(g, cap=4, b2b_value=1.0)
    assert rd == -2.0 and bd == 1.0
    g2 = MarketGame("y", dt.date(2024, 1, 1), "2023-24", "A", "B", 100, 90, 0.5, 6, 9.0, None)
    assert ms.rest_features(g2, cap=4, b2b_value=1.0) is None
    counts = ms.rest_value_counts([g, g2])
    assert counts[1.0] == 1 and counts[None] == 1


def test_loader_reads_rest_columns(tmp_path):
    from office.sports.nba import market_csv
    f = tmp_path / "m.csv"
    f.write_text("date_utc,week,home_team,away_team,home_no_vig_close_prob,home_won,home_score,away_score,n_books,season,home_rest,away_rest\n"
                 "2023-10-25,1,A,B,0.6,1,110,100,6,2023-24,2,\n")
    games, problems = market_csv.load(f)
    assert len(games) == 1 and games[0].home_rest == 2.0 and games[0].away_rest is None
