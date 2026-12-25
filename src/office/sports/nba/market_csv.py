"""Reader and validator for the CC BY 4.0 dataset "NBA closing prices vs results" (Mendeley Data, Edward Glush /
Bet Better, https://data.mendeley.com/datasets/5mygfmbjsj/1). Credit required wherever it is used.

Columns: date_utc, week, home_team, away_team, home_no_vig_close_prob, home_won, home_score, away_score, n_books,
season, home_rest, away_rest. It has no game ids, so a game is identified by date + home + away.
"""
from __future__ import annotations

import csv
import datetime as dt
from dataclasses import dataclass

REQUIRED = ["date_utc", "home_team", "away_team", "home_no_vig_close_prob", "home_won", "home_score", "away_score",
            "n_books", "season"]


@dataclass(frozen=True)
class MarketGame:
    game_id: str
    date: dt.date
    season: str
    home: str
    away: str
    home_score: int
    away_score: int
    p_market: float          # no-vig closing probability that the home team wins
    n_books: int
    home_rest: float | None = None   # as supplied by the dataset (meaning printed by eval_market_signals.py)
    away_rest: float | None = None

    @property
    def margin(self) -> float:
        return float(self.home_score - self.away_score)

    @property
    def home_won(self) -> int:
        return 1 if self.home_score > self.away_score else 0


def _opt(v):
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def load(path) -> tuple[list[MarketGame], list[str]]:
    """Returns (games, problems). Problems are strings; rows with a problem are dropped, never repaired."""
    games, problems = [], []
    seen: set[str] = set()
    with open(path, newline="", encoding="utf-8-sig") as f:
        rd = csv.DictReader(f)
        missing = [c for c in REQUIRED if c not in (rd.fieldnames or [])]
        if missing:
            raise ValueError(f"missing columns: {missing}")
        for i, r in enumerate(rd, start=2):
            try:
                d = dt.date.fromisoformat(r["date_utc"].strip())
                hs, as_ = int(float(r["home_score"])), int(float(r["away_score"]))
                p = float(r["home_no_vig_close_prob"])
                won = int(float(r["home_won"]))
                nb = int(float(r["n_books"]))
            except (ValueError, TypeError, AttributeError):
                problems.append(f"line {i}: unreadable value")
                continue
            home, away = r["home_team"].strip(), r["away_team"].strip()
            if not (0.0 < p < 1.0):
                problems.append(f"line {i}: probability {p} outside (0,1)")
                continue
            if hs == as_:
                problems.append(f"line {i}: tied score {hs}-{as_}")
                continue
            if won != (1 if hs > as_ else 0):
                problems.append(f"line {i}: home_won={won} disagrees with score {hs}-{as_}")
                continue
            hr, ar = _opt(r.get("home_rest")), _opt(r.get("away_rest"))
            gid = f"{d.isoformat()}|{home}|{away}"
            if gid in seen:
                problems.append(f"line {i}: duplicate game {gid}")
                continue
            seen.add(gid)
            games.append(MarketGame(gid, d, r["season"].strip(), home, away, hs, as_, p, nb, hr, ar))
    games.sort(key=lambda g: (g.date, g.game_id))
    return games, problems
