"""Opponent-adjusted team-strength model (the Phase 2 baseline).

Equations (validated in docs/MODEL.md before coding):
    response   m_g = home_points - away_points       (points; positive = home team won by that much)
    model      m_g = beta * H_g + theta_home(g) - theta_away(g) + e_g
               H_g = 1 if the game has a true home team, 0 at a neutral site (no home-court term)
               theta_t = strength of team t in points per game vs an average team (+ = better)
    fit        minimise  sum_g w_g (m_g - x_g.c)^2 + lambda * sum_t theta_t^2      (beta is NOT penalised)
               w_g = 0.5 ** (age_in_days / halflife_days)        (recent games count more)
    leakage    a prediction for date D uses ONLY games with game date < D (strictly before).
    noise      e_g ~ Normal(0, sigma^2); sigma is NOT fitted here (in-sample residuals are too optimistic).
               It is estimated from out-of-sample walk-forward errors and passed in by the caller.
Only this file does the maths; it never touches the database.
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class GameRow:
    game_id: str
    date: dt.date            # Eastern game date
    home_id: str
    away_id: str
    neutral: bool
    margin: float            # home_points - away_points


@dataclass
class StrengthModel:
    teams: list[str]
    theta: np.ndarray        # points per game, one per team
    beta: float              # home-court advantage in points
    lam: float
    halflife_days: float
    as_of: dt.date           # trained on games strictly before this date
    n_games: int
    eff_n: float             # sum of weights
    a_inv: np.ndarray        # (X'WX + lambda P)^-1  (for parameter uncertainty)
    xtwx: np.ndarray         # X'WX
    resid_rmse_in_sample: float   # information only. NOT used as sigma.

    def index(self, team_id: str) -> int | None:
        try:
            return self.teams.index(team_id)
        except ValueError:
            return None


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _row(model_teams: dict[str, int], home_id: str, away_id: str, neutral: bool, n_cols: int) -> np.ndarray:
    x = np.zeros(n_cols)
    x[0] = 0.0 if neutral else 1.0
    if home_id in model_teams:
        x[1 + model_teams[home_id]] += 1.0
    if away_id in model_teams:
        x[1 + model_teams[away_id]] -= 1.0
    return x


@dataclass
class Prepared:
    """All games turned into arrays once, so a walk-forward run can refit thousands of times quickly."""
    teams: list[str]
    x: np.ndarray            # (n_games, 1 + n_teams): home term, then +1 home / -1 away team columns
    y: np.ndarray            # margins
    day: np.ndarray          # game date as an ordinal day number


def prepare(games: list[GameRow]) -> Prepared:
    rows = [g for g in games if g.margin is not None]
    if not rows:
        raise ValueError("no games")
    teams = sorted({g.home_id for g in rows} | {g.away_id for g in rows})
    ix = {t: i for i, t in enumerate(teams)}
    p = 1 + len(teams)
    x = np.vstack([_row(ix, g.home_id, g.away_id, g.neutral, p) for g in rows])
    return Prepared(teams=teams, x=x, y=np.array([g.margin for g in rows], dtype=float),
                    day=np.array([g.date.toordinal() for g in rows]))


def fit_prepared(prep: Prepared, *, as_of: dt.date, lam: float, halflife_days: float) -> StrengthModel:
    if lam <= 0 or halflife_days <= 0:
        raise ValueError("lam and halflife_days must be positive")
    mask = prep.day < as_of.toordinal()                   # <- the leakage guard: strictly before as_of
    if not mask.any():
        raise ValueError("no games before as_of")
    x, y = prep.x[mask], prep.y[mask]
    w = 0.5 ** ((as_of.toordinal() - prep.day[mask]) / halflife_days)
    p = x.shape[1]
    xtwx = x.T @ (w[:, None] * x)
    pen = np.eye(p) * lam
    pen[0, 0] = 0.0                                       # home advantage is not shrunk
    a_inv = np.linalg.inv(xtwx + pen)
    coef = a_inv @ (x.T @ (w * y))
    resid = y - x @ coef
    rmse = float(np.sqrt(np.sum(w * resid ** 2) / np.sum(w)))
    return StrengthModel(teams=prep.teams, theta=coef[1:], beta=float(coef[0]), lam=lam,
                         halflife_days=halflife_days, as_of=as_of, n_games=int(mask.sum()),
                         eff_n=float(w.sum()), a_inv=a_inv, xtwx=xtwx, resid_rmse_in_sample=rmse)


def fit(games: list[GameRow], *, as_of: dt.date, lam: float, halflife_days: float) -> StrengthModel:
    return fit_prepared(prepare(games), as_of=as_of, lam=lam, halflife_days=halflife_days)


def expected_margin(m: StrengthModel, home_id: str, away_id: str, neutral: bool) -> float:
    """Points by which the home team is expected to win. A team the model has never seen gets theta = 0."""
    h = m.index(home_id)
    a = m.index(away_id)
    mu = 0.0 if neutral else m.beta
    if h is not None:
        mu += float(m.theta[h])
    if a is not None:
        mu -= float(m.theta[a])
    return mu


def margin_se(m: StrengthModel, home_id: str, away_id: str, neutral: bool, sigma: float) -> float:
    """Standard error of the expected margin from PARAMETER uncertainty only (sandwich form for ridge).
    It does not include model misspecification, so treat p_lo/p_hi built from it as optimistic."""
    ix = {t: i for i, t in enumerate(m.teams)}
    x = _row(ix, home_id, away_id, neutral, 1 + len(m.teams))
    cov = (sigma ** 2) * (m.a_inv @ m.xtwx @ m.a_inv)
    return float(math.sqrt(max(x @ cov @ x, 0.0)))


# ---------- probabilities from a normal margin with a continuity correction (margins are whole points) ----------

def spread_probs(mu: float, sigma: float, line_home: float) -> tuple[float, float, float]:
    """(win, push, lose) for a bet on the HOME side with handicap line_home (e.g. -3.5 = home gives 3.5 points).
    Home wins the bet when margin + line_home > 0. Whole-number lines can push."""
    if sigma <= 0:
        raise ValueError("sigma must be positive")
    t = -line_home                                   # home must win by MORE than t
    if float(t).is_integer():
        win = 1.0 - _norm_cdf((t + 0.5 - mu) / sigma)
        push = _norm_cdf((t + 0.5 - mu) / sigma) - _norm_cdf((t - 0.5 - mu) / sigma)
    else:
        win = 1.0 - _norm_cdf((t - mu) / sigma)
        push = 0.0
    return win, push, 1.0 - win - push


def moneyline_probs(mu: float, sigma: float) -> tuple[float, float]:
    """(P home wins, P away wins). The NBA has no ties, so the tiny tie mass is removed and the two sum to 1."""
    win, tie, lose = spread_probs(mu, sigma, 0.0)
    return win / (win + lose), lose / (win + lose)
