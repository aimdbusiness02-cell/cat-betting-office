from office.gateway.budget import decide

BASE = dict(daily_cap=1000, monthly_cap=10000, reserve_fraction=0.25)


def test_normal_call_allowed():
    assert decide(units=100, priority=1, used_today=0, used_month=0, **BASE).ok


def test_daily_and_monthly_caps_block_even_critical():
    assert not decide(units=100, priority=0, used_today=950, used_month=0, **BASE).ok
    assert not decide(units=100, priority=0, used_today=0, used_month=9950, **BASE).ok


def test_reserve_blocks_noncritical_but_not_critical():
    # 750 = 1000 * (1 - 0.25): above it only priority 0 may spend
    assert not decide(units=100, priority=1, used_today=700, used_month=0, **BASE).ok
    assert decide(units=100, priority=0, used_today=700, used_month=0, **BASE).ok
    assert decide(units=50, priority=1, used_today=700, used_month=0, **BASE).ok   # lands exactly on 750


def test_exact_cap_boundary():
    assert decide(units=100, priority=0, used_today=900, used_month=0, **BASE).ok
    assert not decide(units=101, priority=0, used_today=900, used_month=0, **BASE).ok


def test_call_cost_reads_header_case_insensitively_and_falls_back():
    from office.providers.rundown import call_cost
    assert call_cost({"X-Datapoints": "96"}, "x-datapoints", 91) == (96.0, False)
    assert call_cost({}, "x-datapoints", 91) == (91.0, True)
    assert call_cost({"x-datapoints": "abc"}, "x-datapoints", 91) == (91.0, True)
