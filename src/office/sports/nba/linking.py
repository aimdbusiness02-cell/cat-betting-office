"""Link a provider odds event to one of our games. Pure. Never guesses: ambiguous or missing -> None."""
from __future__ import annotations

import datetime as dt


def choose_game(home_id: str, away_id: str, event_time: dt.datetime, games: list[dict],
                window_hours: float = 6) -> str | None:
    """games: dicts with game_id, home_team_id, away_team_id, neutral_site, tipoff_utc (aware datetimes).
    Same orientation always matches. Swapped orientation matches only for neutral-site games, where the
    two sources may name different 'home' teams."""
    hits = []
    for g in games:
        if g["tipoff_utc"] is None:
            continue
        if abs((g["tipoff_utc"] - event_time).total_seconds()) > window_hours * 3600:
            continue
        same = g["home_team_id"] == home_id and g["away_team_id"] == away_id
        swapped = g["home_team_id"] == away_id and g["away_team_id"] == home_id and g["neutral_site"]
        if same or swapped:
            hits.append(g["game_id"])
    return hits[0] if len(hits) == 1 else None
