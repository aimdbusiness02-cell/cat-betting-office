"""Closing reference from one odds snapshot. Pure: no database, no network.

For one event and one market, take the books in the consensus list that quote BOTH sides at the SAME line, de-vig each
book's pair, and average. The line used is the most common one among those books (the 'closing line'). A bet is only
comparable to this reference when its own line equals the closing line (see clv.clv_for_bet)."""
from __future__ import annotations

from collections import Counter

from office.betting.clv import devig_two_way

PAIRS = {"moneyline": ("home", "away"), "spread": ("home", "away"), "total": ("over", "under")}


def reference(lines: list[dict], market: str, books: list[str], min_books: int = 2) -> dict | None:
    """lines = rows of one event from one snapshot (bookmaker, market, side, point, price_decimal).
    Returns {'line': {side: point or None}, 'p': {side: fair probability}, 'n_books': int} or None."""
    a, b = PAIRS[market]
    by_book: dict[str, dict[str, dict]] = {}
    for x in lines:
        if x["market"] == market and x["bookmaker"] in books:
            by_book.setdefault(x["bookmaker"], {})[x["side"]] = x
    quotes = []                                     # (key, p_a, p_b) per book quoting both sides coherently
    for bk, sides in by_book.items():
        if a not in sides or b not in sides:
            continue
        xa, xb = sides[a], sides[b]
        if market == "moneyline":
            key = None
        elif market == "spread":
            if xa["point"] is None or xb["point"] is None or xa["point"] != -xb["point"]:
                continue
            key = float(xa["point"])                # the home handicap
        else:
            if xa["point"] is None or xa["point"] != xb["point"]:
                continue
            key = float(xa["point"])
        pa, pb = devig_two_way(float(xa["price_decimal"]), float(xb["price_decimal"]))
        quotes.append((key, pa, pb))
    if not quotes:
        return None
    counts = Counter(k for k, _, _ in quotes)
    top = max(counts.values())
    key = sorted((k for k, c in counts.items() if c == top), key=lambda k: (k is None, abs(k) if k is not None else 0, k or 0))[0]
    at = [(pa, pb) for k, pa, pb in quotes if k == key]
    if len(at) < min_books:
        return None
    p_a = sum(x for x, _ in at) / len(at)
    p_b = sum(y for _, y in at) / len(at)
    if market == "moneyline":
        line = {a: None, b: None}
    elif market == "spread":
        line = {"home": key, "away": -key}
    else:
        line = {"over": key, "under": key}
    return {"line": line, "p": {a: p_a, b: p_b}, "n_books": len(at)}
