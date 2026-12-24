"""Stake sizing: fractional Kelly with pushes, per-bet and per-day caps. Pure functions (see docs/BETTING.md)."""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Rules:
    kelly_fraction: float
    max_bet_fraction: float
    max_day_fraction: float
    min_stake: float


def rules_from_config(cfg: dict) -> Rules:
    return Rules(float(cfg["kelly_fraction"]), float(cfg["max_bet_fraction"]),
                 float(cfg["max_day_fraction"]), float(cfg["min_stake"]))


def full_kelly(p_win: float, p_lose: float, decimal_odds: float) -> float:
    """f* = (p b - q) / (b (p + q)), floored at 0. p_win + p_lose <= 1 (the rest is the push probability)."""
    if decimal_odds <= 1.0:
        raise ValueError("decimal odds must be above 1")
    if p_win < 0 or p_lose < 0 or p_win + p_lose > 1 + 1e-9 or p_win + p_lose <= 0:
        raise ValueError("invalid probabilities")
    b = decimal_odds - 1.0
    return max(0.0, (p_win * b - p_lose) / (b * (p_win + p_lose)))


def _floor_cents(x: float) -> float:
    return math.floor(x * 100 + 1e-9) / 100.0


def stake(bankroll: float, p_win: float, p_lose: float, decimal_odds: float, rules: Rules,
          day_start_bankroll: float, staked_today: float) -> dict:
    """Returns {'stake', 'kelly_full', 'reason'}. stake is 0.0 when no bet should be placed."""
    f = full_kelly(p_win, p_lose, decimal_odds)
    if f <= 0:
        return {"stake": 0.0, "kelly_full": f, "reason": "no edge at these odds"}
    want = bankroll * min(rules.kelly_fraction * f, rules.max_bet_fraction)
    room = rules.max_day_fraction * day_start_bankroll - staked_today
    if room <= 0:
        return {"stake": 0.0, "kelly_full": f, "reason": "daily exposure cap reached"}
    s = _floor_cents(min(want, room, bankroll))
    if s < rules.min_stake:
        return {"stake": 0.0, "kelly_full": f, "reason": "below minimum stake"}
    why = "daily cap" if s < _floor_cents(min(want, bankroll)) else ("bet cap" if want >= bankroll * rules.max_bet_fraction - 1e-9 else "kelly")
    return {"stake": s, "kelly_full": f, "reason": why}
