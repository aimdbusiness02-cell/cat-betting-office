"""Grade a paper bet from the FINAL score. Pure functions (see docs/BETTING.md)."""
from __future__ import annotations

from dataclasses import dataclass

WIN, PUSH, LOSE = "win", "push", "lose"


@dataclass(frozen=True)
class Result:
    outcome: str      # win / push / lose
    profit: float     # pesos; win = stake*(d-1), push = 0, lose = -stake


def _profit(outcome: str, stake: float, decimal_odds: float) -> float:
    if outcome == WIN:
        return round(stake * (decimal_odds - 1.0), 2)
    if outcome == PUSH:
        return 0.0
    return -round(stake, 2)


def _check(final: bool, home: int, away: int):
    if not final:
        raise ValueError("game is not final: refusing to grade")
    if home < 0 or away < 0:
        raise ValueError("invalid score")


def grade_moneyline(side: str, home: int, away: int, stake: float, decimal_odds: float, final: bool = True) -> Result:
    _check(final, home, away)
    if home == away:
        raise ValueError("tied final score: data error (NBA games cannot tie)")
    won = (home > away) if side == "home" else (away > home)
    if side not in ("home", "away"):
        raise ValueError("side must be 'home' or 'away'")
    o = WIN if won else LOSE
    return Result(o, _profit(o, stake, decimal_odds))


def grade_spread(side: str, handicap: float, home: int, away: int, stake: float, decimal_odds: float,
                 final: bool = True) -> Result:
    """handicap is the number added to the bet side's own margin (e.g. home -3.5: home must win by 4 or more)."""
    _check(final, home, away)
    if side not in ("home", "away"):
        raise ValueError("side must be 'home' or 'away'")
    own = (home - away) if side == "home" else (away - home)
    v = own + handicap
    o = WIN if v > 0 else (PUSH if v == 0 else LOSE)
    return Result(o, _profit(o, stake, decimal_odds))


def grade_total(side: str, line: float, home: int, away: int, stake: float, decimal_odds: float,
                final: bool = True) -> Result:
    _check(final, home, away)
    if side not in ("over", "under"):
        raise ValueError("side must be 'over' or 'under'")
    t = home + away
    if t == line:
        o = PUSH
    elif (t > line) == (side == "over"):
        o = WIN
    else:
        o = LOSE
    return Result(o, _profit(o, stake, decimal_odds))
