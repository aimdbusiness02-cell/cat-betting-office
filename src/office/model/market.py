"""Pure helpers for comparing the model with the market's closing probabilities. No database, no network.

Conventions: p = probability that the HOME team wins, y = 1 if it did. Log loss is in nats (lower is better).
"""
from __future__ import annotations

import math

import numpy as np

EPS = 1e-6


def per_game_log_loss(p: np.ndarray, y: np.ndarray) -> np.ndarray:
    p = np.clip(np.asarray(p, dtype=float), EPS, 1 - EPS)
    y = np.asarray(y, dtype=float)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def log_loss(p, y) -> float:
    return float(np.mean(per_game_log_loss(p, y)))


def brier(p, y) -> float:
    return float(np.mean((np.asarray(p, dtype=float) - np.asarray(y, dtype=float)) ** 2))


def logit(p) -> np.ndarray:
    p = np.clip(np.asarray(p, dtype=float), EPS, 1 - EPS)
    return np.log(p / (1 - p))


def inv_logit(z) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.asarray(z, dtype=float)))


def paired_log_loss_gain(p_new, p_ref, y) -> dict:
    """Mean per-game log-loss advantage of `p_new` over `p_ref` (positive = p_new is better), with its standard
    error (games are treated as independent) and the t-ratio. |t| below about 2 means the gap is within noise."""
    d = per_game_log_loss(p_ref, y) - per_game_log_loss(p_new, y)
    n = len(d)
    mean = float(d.mean())
    se = float(d.std(ddof=1) / math.sqrt(n)) if n > 1 else float("nan")
    return {"n": n, "gain": mean, "se": se, "t": mean / se if se and se > 0 else float("nan")}


def logistic_fit(x: np.ndarray, y: np.ndarray, iters: int = 100) -> dict:
    """Plain logistic regression y ~ intercept + x @ coef (Newton's method). Returns coefficients and standard
    errors, intercept first."""
    x = np.asarray(x, dtype=float)
    if x.ndim == 1:
        x = x[:, None]
    y = np.asarray(y, dtype=float)
    a = np.column_stack([np.ones(len(y)), x])
    beta = np.zeros(a.shape[1])
    for _ in range(iters):
        q = inv_logit(a @ beta)
        w = q * (1 - q)
        step = np.linalg.solve(a.T @ (a * w[:, None]) + 1e-10 * np.eye(a.shape[1]), a.T @ (y - q))
        beta = beta + step
        if np.max(np.abs(step)) < 1e-10:
            break
    q = inv_logit(a @ beta)
    cov = np.linalg.inv(a.T @ (a * (q * (1 - q))[:, None]))
    return {"coef": beta.tolist(), "se": np.sqrt(np.diag(cov)).tolist(), "n": int(len(y))}


def predict_logistic(fit: dict, x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=float)
    if x.ndim == 1:
        x = x[:, None]
    return inv_logit(fit["coef"][0] + x @ np.array(fit["coef"][1:]))
