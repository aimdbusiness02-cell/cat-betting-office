"""Stand-ins for injury / lineup news, built ONLY from market prices and the schedule. Pure: no database, no network.

Idea: a team's market-implied strength (from past closing prices) moves slowly. When tonight's price disagrees with it
by several points, something about the team's availability probably changed. We cannot say what: it is a "the market
sees a change" flag, never an injury claim. Whether it predicts anything beyond the price itself is tested, not assumed.

Conventions: home perspective. shock > 0 means the market rates the HOME team stronger than its own history predicts.
"""
from __future__ import annotations

import collections
import datetime as dt
import math
from statistics import NormalDist

import numpy as np

from office.model import market as mk
from office.model import walkforward as wf
from office.model.strength import GameRow, prepare

_ND = NormalDist()


def _z(p) -> float:
    return _ND.inv_cdf(min(max(float(p), 1e-6), 1 - 1e-6))


def implied_margin(p_home: float, sigma: float) -> float:
    """Home margin (points) at which a normal(margin; sigma) model gives this win probability."""
    return sigma * _z(p_home)


def sigma_from_market(p_home, margin) -> float:
    """Least-squares slope (through the origin) of actual margin on z = Phi^-1(p): the points-per-z-unit the market's
    probabilities carry. Fit on tune seasons only."""
    z = np.array([_z(p) for p in p_home])
    m = np.asarray(margin, dtype=float)
    return float(z @ m / (z @ z))


def _rows(games, sigma: float) -> list[GameRow]:
    return [GameRow(g.game_id, g.date, g.home, g.away, False, implied_margin(g.p_market, sigma)) for g in games]


def tune_market_ratings(games, *, sigma, lam_grid, halflife_grid, start: dt.date, end: dt.date, min_games: int) -> dict:
    rows = _rows(games, sigma)
    prep = prepare(rows)
    best = None
    for lam in lam_grid:
        for hl in halflife_grid:
            preds = wf.run(rows, lam=lam, halflife_days=hl, start=start, end=end, min_games=min_games, prep=prep)
            r = wf.rmse(preds)
            if best is None or r < best["rmse"]:
                best = {"lambda": lam, "halflife": hl, "rmse": r, "n": len(preds)}
    return best


def market_shocks(games, *, sigma, lam, halflife, min_games: int, start=None, end=None) -> dict[str, float]:
    """game_id -> (market-implied margin) - (margin predicted from the team ratings built on EARLIER market prices)."""
    rows = _rows(games, sigma)
    start = start or min(g.date for g in games)
    end = end or max(g.date for g in games)
    preds = wf.run(rows, lam=lam, halflife_days=halflife, start=start, end=end, min_games=min_games)
    return {p.game_id: p.margin - p.mu for p in preds}      # Pred.margin is the market-implied margin here


def shock_persistence(games, shocks: dict[str, float]) -> dict:
    """Lag-1 correlation of a team's consecutive shocks (team perspective). A positive value means the market keeps
    seeing the same change from game to game (like a player missing a stretch), not one-off noise."""
    by_team: dict[str, list[float]] = collections.defaultdict(list)
    for g in sorted(games, key=lambda g: (g.date, g.game_id)):
        s = shocks.get(g.game_id)
        if s is None:
            continue
        by_team[g.home].append(s)
        by_team[g.away].append(-s)
    x, y = [], []
    for lst in by_team.values():
        x += lst[:-1]
        y += lst[1:]
    n = len(x)
    if n < 30:
        return {"n": n, "r": float("nan"), "lo": float("nan"), "hi": float("nan")}
    r = float(np.corrcoef(x, y)[0, 1])
    se = 1.0 / math.sqrt(n - 3)
    return {"n": n, "r": r, "lo": math.tanh(math.atanh(r) - 1.96 * se), "hi": math.tanh(math.atanh(r) + 1.96 * se)}


def rest_value_counts(games) -> dict:
    c = collections.Counter()
    for g in games:
        for v in (g.home_rest, g.away_rest):
            c[v] += 1
    return dict(sorted(c.items(), key=lambda kv: (kv[0] is None, kv[0])))


def rest_features(g, cap: float, b2b_value: float):
    """(capped rest difference home-away, back-to-back difference home-away) or None if rest is missing."""
    if g.home_rest is None or g.away_rest is None:
        return None
    hr, ar = min(g.home_rest, cap), min(g.away_rest, cap)
    return hr - ar, (1.0 if g.home_rest == b2b_value else 0.0) - (1.0 if g.away_rest == b2b_value else 0.0)


FEATURES = ["shock", "rest_diff", "b2b_diff", "placebo"]


def build_records(games, shocks, *, cap: float, b2b_value: float, seed: int) -> list[dict]:
    """One record per game that has a shock and rest values. `placebo` is the shock shuffled within its season: a
    feature that carries no information, to prove the test does not invent signals."""
    rng = np.random.default_rng(seed)
    recs = []
    for g in games:
        f = rest_features(g, cap, b2b_value)
        if g.game_id in shocks and f is not None:
            recs.append({"id": g.game_id, "season": g.season, "y": g.home_won, "p_market": g.p_market,
                         "shock": shocks[g.game_id], "rest_diff": f[0], "b2b_diff": f[1], "placebo": 0.0})
    for season in {r["season"] for r in recs}:
        idx = [i for i, r in enumerate(recs) if r["season"] == season]
        vals = np.array([recs[i]["shock"] for i in idx])
        rng.shuffle(vals)
        for i, v in zip(idx, vals):
            recs[i]["placebo"] = float(v)
    return recs


def _x(recs, names):
    cols = [mk.logit([r["p_market"] for r in recs])] + [np.array([r[n] for r in recs], dtype=float) for n in names]
    return np.column_stack(cols), np.array([r["y"] for r in recs], dtype=float)


def coef_table(recs, names) -> list[dict]:
    """logit(win) ~ a + b*logit(market) + sum c_k * feature_k.  A feature the market already prices has c_k near 0."""
    x, y = _x(recs, names)
    fit = mk.logistic_fit(x, y)
    labels = ["intercept", "logit(market)"] + list(names)
    return [{"name": n, "coef": c, "se": s, "t": c / s} for n, c, s in zip(labels, fit["coef"], fit["se"])]


def out_of_sample(recs, names, fit_seasons, test_seasons) -> dict | None:
    fit = [r for r in recs if r["season"] in fit_seasons]
    test = [r for r in recs if r["season"] in test_seasons]
    if len(fit) < 200 or len(test) < 100:
        return None
    xf, yf = _x(fit, names)
    xt, yt = _x(test, names)
    full = mk.logistic_fit(xf, yf)
    base = mk.logistic_fit(xf[:, :1], yf)
    p_full = mk.predict_logistic(full, xt)
    p_base = mk.predict_logistic(base, xt[:, :1])
    return {"n_fit": len(yf), "n_test": len(yt), "ll_market_raw": mk.log_loss(mk.inv_logit(xt[:, 0]), yt),
            "ll_market_recalibrated": mk.log_loss(p_base, yt), "ll_with_features": mk.log_loss(p_full, yt),
            "gain_vs_recalibrated_market": mk.paired_log_loss_gain(p_full, p_base, yt)}


def stand_down_table(recs, p_model: dict[str, float], buckets: int) -> list[dict]:
    """Split games into equal groups by |shock|. In each, how does our results-based model do against the market?
    If it does clearly worse where the market surprises, 'pass when the market surprises' is justified."""
    rs = [r for r in recs if r["id"] in p_model]
    order = sorted(rs, key=lambda r: abs(r["shock"]))
    out = []
    for b in range(buckets):
        sub = order[b * len(order) // buckets:(b + 1) * len(order) // buckets]
        if len(sub) < 30:
            continue
        y = np.array([r["y"] for r in sub], dtype=float)
        pm = np.array([p_model[r["id"]] for r in sub])
        pk = np.array([r["p_market"] for r in sub])
        out.append({"bucket": b + 1, "n": len(sub), "abs_shock_min": abs(sub[0]["shock"]), "abs_shock_max": abs(sub[-1]["shock"]),
                    "ll_model": mk.log_loss(pm, y), "ll_market": mk.log_loss(pk, y),
                    "model_vs_market": mk.paired_log_loss_gain(pm, pk, y)})
    return out
