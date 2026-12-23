"""Walk-forward evaluation of the strength model. Pure: no database, no network.

For every game date D in the evaluation range the model is refitted on games dated strictly before D and then
predicts the games on D. All errors are therefore out-of-sample. Metrics are reported with their sample sizes.
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass

import numpy as np

from office.model.strength import GameRow, Prepared, expected_margin, fit_prepared, moneyline_probs, prepare


@dataclass(frozen=True)
class Pred:
    game_id: str
    date: dt.date
    mu: float                # predicted home margin (points)
    margin: float            # actual home margin
    p_base: float            # baseline: share of home wins in all games before this date
    mu_base: float = 0.0     # baseline: average home margin in all games before this date


def run(games: list[GameRow], *, lam: float, halflife_days: float, start: dt.date, end: dt.date,
        min_games: int, prep: Prepared | None = None) -> list[Pred]:
    games = sorted((g for g in games if g.margin is not None), key=lambda g: g.date)
    prep = prep or prepare(games)
    by_date: dict[dt.date, list[GameRow]] = {}
    for g in games:
        by_date.setdefault(g.date, []).append(g)
    out: list[Pred] = []
    seen = wins = 0                                    # running counts of games / home wins before the date
    msum = 0.0                                         # running sum of margins before the date
    for d in sorted(by_date):
        todays = by_date[d]
        if start <= d <= end and seen >= min_games:
            model = fit_prepared(prep, as_of=d, lam=lam, halflife_days=halflife_days)
            base, base_mu = wins / seen, msum / seen
            for g in todays:
                out.append(Pred(g.game_id, d, expected_margin(model, g.home_id, g.away_id, g.neutral), g.margin, base, base_mu))
        seen += len(todays)
        wins += sum(1 for g in todays if g.margin > 0)
        msum += sum(g.margin for g in todays)
    return out


def rmse(preds: list[Pred]) -> float:
    return float(np.sqrt(np.mean([(p.margin - p.mu) ** 2 for p in preds])))


def _logit(p: np.ndarray) -> np.ndarray:
    return np.log(p / (1 - p))


def recalibration(p: np.ndarray, y: np.ndarray) -> dict:
    """Logistic regression y ~ a + b * logit(p). A well calibrated model has b near 1 and a near 0."""
    z = _logit(np.clip(p, 1e-6, 1 - 1e-6))
    x = np.column_stack([np.ones_like(z), z])
    beta = np.array([0.0, 1.0])
    for _ in range(50):
        q = 1 / (1 + np.exp(-(x @ beta)))
        grad = x.T @ (y - q)
        hess = x.T @ (x * (q * (1 - q))[:, None])
        step = np.linalg.solve(hess, grad)
        beta = beta + step
        if np.max(np.abs(step)) < 1e-10:
            break
    q = 1 / (1 + np.exp(-(x @ beta)))
    cov = np.linalg.inv(x.T @ (x * (q * (1 - q))[:, None]))
    return {"intercept": float(beta[0]), "slope": float(beta[1]),
            "slope_se": float(math.sqrt(cov[1, 1])), "intercept_se": float(math.sqrt(cov[0, 0]))}


def metrics(preds: list[Pred], sigma: float) -> dict:
    n = len(preds)
    if n < 30:
        raise ValueError(f"only {n} predictions: too few to report")
    mu = np.array([p.mu for p in preds])
    m = np.array([p.margin for p in preds])
    y = (m > 0).astype(float)
    p_home = np.array([moneyline_probs(float(x), sigma)[0] for x in mu])
    pb = np.array([p.p_base for p in preds])
    pc = np.clip(p_home, 1e-6, 1 - 1e-6)
    pbc = np.clip(pb, 1e-6, 1 - 1e-6)
    ll = float(-np.mean(y * np.log(pc) + (1 - y) * np.log(1 - pc)))
    llb = float(-np.mean(y * np.log(pbc) + (1 - y) * np.log(1 - pbc)))
    bins = []
    edges = [0.0, 0.3, 0.45, 0.55, 0.7, 1.0]
    for lo, hi in zip(edges[:-1], edges[1:]):
        k = (p_home >= lo) & (p_home < hi if hi < 1 else p_home <= hi)
        if k.sum():
            bins.append({"range": f"{lo:.2f}-{hi:.2f}", "n": int(k.sum()),
                         "mean_p": float(p_home[k].mean()), "home_win_rate": float(y[k].mean())})
    mub = np.array([p.mu_base for p in preds])
    return {"n": n, "mae": float(np.mean(np.abs(m - mu))), "rmse": float(np.sqrt(np.mean((m - mu) ** 2))),
            "rmse_baseline": float(np.sqrt(np.mean((m - mub) ** 2))),
            "bias_points": float(np.mean(m - mu)), "accuracy": float(np.mean((mu > 0) == (m > 0))),
            "log_loss": ll, "log_loss_baseline": llb, "log_loss_gain_vs_baseline": llb - ll,
            "brier": float(np.mean((p_home - y) ** 2)), "brier_baseline": float(np.mean((pb - y) ** 2)),
            "recalibration": recalibration(p_home, y), "bins": bins, "sigma_used": sigma}


def residual_summary(preds: list[Pred]) -> dict:
    """Is the noise really normal? Reports the usual and the robust spread, and the excess kurtosis (0 = normal)."""
    e = np.array([p.margin - p.mu for p in preds])
    sd = float(e.std())
    q75, q25 = np.percentile(e, [75, 25])
    kurt = float(np.mean(((e - e.mean()) / sd) ** 4) - 3.0)
    return {"n": len(e), "sd": sd, "robust_sd_from_iqr": float((q75 - q25) / 1.349), "excess_kurtosis": kurt}


def best_sigma_for_win_probability(preds: list[Pred], grid=None) -> float:
    """The noise scale that gives the best log loss on home wins (it weights the centre of the distribution,
    which is what moneyline and spread probabilities depend on, more than the blow-out tails that inflate RMSE)."""
    grid = grid if grid is not None else np.arange(8.0, 18.01, 0.1)
    mu = np.array([p.mu for p in preds])
    y = np.array([1.0 if p.margin > 0 else 0.0 for p in preds])
    best, best_ll = None, 1e9
    for sg in grid:
        pr = np.clip(np.array([moneyline_probs(float(x), float(sg))[0] for x in mu]), 1e-6, 1 - 1e-6)
        ll = float(-np.mean(y * np.log(pr) + (1 - y) * np.log(1 - pr)))
        if ll < best_ll:
            best, best_ll = float(sg), ll
    return best


def offset_calibration(preds: list[Pred], sigma: float, offsets=(-9.5, -6.5, -3.5, -0.5, 0.5, 3.5, 6.5, 9.5)) -> list[dict]:
    """Spread calibration without bookmaker lines: for a line sitting d points from the model's expectation,
    the model says P(margin - mu > d) = 1 - Phi(d / sigma). Compare with how often it happened."""
    from statistics import NormalDist
    e = np.array([p.margin - p.mu for p in preds])
    nd = NormalDist()
    rows = []
    for d in offsets:
        pred = 1.0 - nd.cdf(d / sigma)
        obs = float(np.mean(e > d))
        rows.append({"offset": d, "model_p": pred, "observed": obs, "se": float(math.sqrt(obs * (1 - obs) / len(e))), "n": len(e)})
    return rows
