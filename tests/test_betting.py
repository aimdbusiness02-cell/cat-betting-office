import math

import numpy as np
import pytest

from office.betting import clv as C
from office.betting import grading as G
from office.betting import kelly as K

R = K.Rules(0.25, 0.02, 0.05, 10.0)


# ---------- Kelly ----------
def test_kelly_textbook_case():
    # p=0.6 at even money (d=2): f* = 0.2
    assert K.full_kelly(0.6, 0.4, 2.0) == pytest.approx(0.2)


def test_kelly_zero_when_no_edge():
    assert K.full_kelly(0.5, 0.5, 1.9) == 0.0
    assert K.full_kelly(0.4, 0.6, 2.0) == 0.0


def test_kelly_with_push_maximises_growth():
    p, q, d = 0.45, 0.45, 2.3                      # 10% push mass
    f = K.full_kelly(p, q, d)
    b = d - 1
    g = lambda x: p * math.log(1 + x * b) + q * math.log(1 - x)
    xs = np.linspace(0.0, 0.5, 5001)
    best = xs[np.argmax([g(x) for x in xs])]
    assert f == pytest.approx(best, abs=1e-3)


def test_kelly_rejects_bad_input():
    with pytest.raises(ValueError):
        K.full_kelly(0.6, 0.5, 2.0)
    with pytest.raises(ValueError):
        K.full_kelly(0.6, 0.4, 1.0)


def test_stake_caps():
    # huge edge: capped at 2% of 10,000 = 200
    s = K.stake(10000, 0.9, 0.1, 2.0, R, 10000, 0.0)
    assert s["stake"] == 200.0 and s["reason"] == "bet cap"
    # daily cap 500 total, 450 already staked: only 50 left
    s = K.stake(10000, 0.9, 0.1, 2.0, R, 10000, 450.0)
    assert s["stake"] == 50.0 and s["reason"] == "daily cap"
    # cap reached
    assert K.stake(10000, 0.9, 0.1, 2.0, R, 10000, 500.0)["stake"] == 0.0
    # no edge
    assert K.stake(10000, 0.4, 0.6, 2.0, R, 10000, 0.0)["stake"] == 0.0


def test_stake_small_kelly_and_floor_to_cents():
    s = K.stake(10000, 0.52, 0.48, 2.0, R, 10000, 0.0)      # f*=0.04, quarter = 1% = 100
    assert s["stake"] == 100.0 and s["reason"] == "kelly"
    s = K.stake(9999.99, 0.52, 0.48, 2.0, R, 9999.99, 0.0)
    assert s["stake"] == pytest.approx(99.99) and round(s["stake"], 2) == s["stake"]


def test_stake_below_minimum_skipped():
    assert K.stake(10000, 0.5004, 0.4996, 2.0, R, 10000, 0.0)["stake"] == 0.0


# ---------- grading ----------
def test_moneyline():
    assert G.grade_moneyline("home", 110, 100, 100, 1.91) == G.Result("win", 91.0)
    assert G.grade_moneyline("away", 110, 100, 100, 2.5) == G.Result("lose", -100.0)
    with pytest.raises(ValueError):
        G.grade_moneyline("home", 100, 100, 100, 2.0)


def test_spread_win_push_lose():
    # home -3.5, wins by 4 -> win; by 3 -> lose
    assert G.grade_spread("home", -3.5, 104, 100, 100, 1.9).outcome == "win"
    assert G.grade_spread("home", -3.5, 103, 100, 100, 1.9).outcome == "lose"
    # whole number: home -3 wins by exactly 3 -> push, no money moves
    r = G.grade_spread("home", -3.0, 103, 100, 100, 1.9)
    assert r == G.Result("push", 0.0)
    # away +3.5 covers when losing by 3
    assert G.grade_spread("away", 3.5, 103, 100, 100, 1.9).outcome == "win"
    # the two sides of one spread can never both win
    for h, a in [(100, 90), (90, 100), (97, 100)]:
        o1 = G.grade_spread("home", -3.5, h, a, 1, 2).outcome
        o2 = G.grade_spread("away", 3.5, h, a, 1, 2).outcome
        assert {o1, o2} == {"win", "lose"}


def test_total():
    assert G.grade_total("over", 220.5, 120, 101, 100, 1.9).outcome == "win"
    assert G.grade_total("under", 220.5, 120, 101, 100, 1.9).outcome == "lose"
    assert G.grade_total("over", 221.0, 120, 101, 100, 1.9) == G.Result("push", 0.0)
    assert G.grade_total("under", 221.0, 120, 101, 100, 1.9) == G.Result("push", 0.0)


def test_not_final_refused():
    with pytest.raises(ValueError):
        G.grade_total("over", 220.5, 60, 50, 100, 1.9, final=False)


# ---------- CLV ----------
def test_devig_sums_to_one_and_keeps_order():
    pa, pb = C.devig_two_way(1.909, 1.909)
    assert pa == pytest.approx(0.5) and pb == pytest.approx(0.5)
    pa, pb = C.devig_two_way(1.5, 2.7)
    assert pa + pb == pytest.approx(1.0) and pa > pb


def test_clv_sign():
    assert C.clv(2.1, 0.5) == pytest.approx(0.05)      # we got 2.10 on a fair-even market: +5%
    assert C.clv(1.9, 0.5) == pytest.approx(-0.05)
    assert C.clv(2.0, 0.5) == pytest.approx(0.0)


def test_clv_for_bet_moneyline_and_line_moves():
    r = C.clv_for_bet("moneyline", None, None, 2.1, 2.0, 2.0)
    assert r["clv"] == pytest.approx(0.05)
    r = C.clv_for_bet("spread", -3.5, -3.5, 1.95, 1.91, 1.91)
    assert r["clv"] == pytest.approx(1.95 * 0.5 - 1)
    r = C.clv_for_bet("spread", -3.5, -4.5, 1.95, 1.91, 1.91)
    assert r["clv"] is None and r["line_move"] == -1.0
    assert C.clv_for_bet("total", None, 220.5, 1.9, 1.9, 1.9)["clv"] is None


def test_bootstrap_interval_covers_known_mean():
    rng = np.random.default_rng(3)
    v = rng.normal(0.02, 0.1, 2000)
    r = C.mean_with_bootstrap(v)
    assert r["lo"] < 0.02 < r["hi"] and r["n"] == 2000
    assert C.mean_with_bootstrap([])["mean"] is None


def test_zero_edge_bettor_has_zero_clv_on_average():
    """If bets are placed at the fair price on a market, average CLV is 0 (it is not free money)."""
    rng = np.random.default_rng(4)
    p = rng.uniform(0.2, 0.8, 5000)
    vals = [C.clv(1.0 / pi, pi) for pi in p]
    assert abs(np.mean(vals)) < 1e-9
