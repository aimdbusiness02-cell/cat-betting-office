"""Closing-line value. Pure functions (definitions and limits in docs/BETTING.md)."""
from __future__ import annotations

import numpy as np


def devig_two_way(odds_a: float, odds_b: float) -> tuple[float, float]:
    """Proportional de-vig of two decimal prices on the two sides of one market. Returns fair probabilities."""
    if odds_a <= 1 or odds_b <= 1:
        raise ValueError("decimal odds must be above 1")
    ia, ib = 1.0 / odds_a, 1.0 / odds_b
    s = ia + ib
    return ia / s, ib / s


def clv(bet_decimal_odds: float, fair_close_prob: float) -> float:
    """Expected return per unit staked, judged at the fair closing probability. > 0 means we beat the close."""
    if not (0.0 < fair_close_prob < 1.0):
        raise ValueError("probability must be in (0,1)")
    return bet_decimal_odds * fair_close_prob - 1.0


def clv_for_bet(market: str, bet_line: float | None, close_line: float | None, bet_decimal_odds: float,
                close_odds_own: float, close_odds_other: float) -> dict:
    """CLV for a bet, or None with the reason when it is not comparable. For spreads/totals the closing LINE must equal
    the bet line; if it moved, CLV is not computed and the move (in points, close - bet) is returned."""
    if market in ("spread", "total"):
        if bet_line is None or close_line is None:
            return {"clv": None, "line_move": None, "reason": "missing line"}
        if bet_line != close_line:
            return {"clv": None, "line_move": close_line - bet_line, "reason": "line moved: not comparable"}
    p_own, _ = devig_two_way(close_odds_own, close_odds_other)
    return {"clv": clv(bet_decimal_odds, p_own), "line_move": 0.0 if market != "moneyline" else None, "reason": "ok"}


def mean_with_bootstrap(values, weights=None, n_boot: int = 4000, seed: int = 0) -> dict:
    """Mean (optionally weighted) with a bootstrap 95% interval over bets."""
    v = np.asarray(values, dtype=float)
    n = len(v)
    if n == 0:
        return {"n": 0, "mean": None, "lo": None, "hi": None}
    w = np.ones(n) if weights is None else np.asarray(weights, dtype=float)
    mean = float(np.sum(w * v) / np.sum(w))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(n_boot, n))
    boots = np.sum(w[idx] * v[idx], axis=1) / np.sum(w[idx], axis=1)
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return {"n": n, "mean": mean, "lo": float(lo), "hi": float(hi)}
