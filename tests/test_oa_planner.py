"""Scheduler logic for the credit-limited source, with a simulated clock. Games are synthetic test input."""
import datetime as dt
import pathlib

import yaml

from office.core.config import ROOT, limits
from office.jobs.oa_planner import Event, bucket, clusters, plan, stamp

CFG = yaml.safe_load(pathlib.Path(ROOT / "config" / "oddsapi.yaml").read_text(encoding="utf-8"))["tick"]
UTC = dt.timezone.utc


def t(day, hh, mm=0):
    return dt.datetime(2026, 12, day, hh, mm, tzinfo=UTC)


# tips 00:00Z, 00:05Z (same cluster) and 02:30Z on the 23rd (7:00, 7:05 and 9:30 pm ET on the 22nd)
EV = [Event("a", t(23, 0, 0), False), Event("b", t(23, 0, 5), False), Event("c", t(23, 2, 30), False)]


def p(now, done=(), events=EV):
    return plan(now, events, set(done), CFG)


def odds(tasks, window):
    return [x for x in tasks if x.kind == "odds" and x.window == window]


def test_clusters_group_close_tips():
    assert clusters([t(23, 0, 5), t(23, 0, 0), t(23, 2, 30), t(23, 0, 0)], 10) == [t(23, 0, 0), t(23, 2, 30)]
    assert clusters([t(23, 0, 0), t(23, 0, 11)], 10) == [t(23, 0, 0), t(23, 0, 11)]


def test_closing_window_boundaries_one_call_per_cluster():
    assert odds(p(t(22, 23, 48)), "closing") == []                       # 12 min before: too early
    s = odds(p(t(22, 23, 49)), "closing")                                 # 11 min before: in
    assert len(s) == 1 and s[0].keys == (("oa_odds:closing", "2026-12-23T00:00Z"),)   # one key for the 2-game cluster
    assert len(odds(p(t(22, 23, 57)), "closing")) == 1                    # 3 min before: still in
    assert odds(p(t(22, 23, 58)), "closing") == []                        # 2 min before: too late
    assert odds(p(t(23, 2, 20)), "closing")[0].keys == (("oa_odds:closing", "2026-12-23T02:30Z"),)


def test_closing_is_only_once_per_cluster():
    first = odds(p(t(22, 23, 52)), "closing")[0]
    assert odds(p(t(22, 23, 56), first.keys), "closing") == []            # done: never spend credits twice


def test_every_5_minute_tick_catches_a_window():
    # the timer ticks every 5 minutes at any phase; the 8-minute window must always contain a tick
    for offset in range(5):
        ticks = [t(22, 23, 40) + dt.timedelta(minutes=offset + 5 * i) for i in range(6)]
        assert any(odds(p(x), "closing") for x in ticks), offset


def test_morning_once_per_et_day_and_only_on_game_days():
    # 15:30Z = 10:30 ET on 12-22; games tip 00:00Z on the 23rd = 7 pm ET on the 22nd
    now = t(22, 15, 30)
    m = odds(p(now), "morning")
    assert len(m) == 1 and m[0].keys == (("oa_odds:morning", "2026-12-22"),)
    assert odds(p(now, m[0].keys), "morning") == []                       # already done
    assert odds(p(t(22, 14, 0)), "morning") == []                         # 9:00 ET: before the morning hour
    assert odds(p(now, events=[]), "morning") == []                       # no games, no credits
    assert odds(p(t(23, 15, 30)), "morning") == []                        # next day, those games are in the past


def test_scores_only_when_a_finished_game_is_waiting():
    now = t(23, 8, 0)                                                      # games tipped 6-8 h ago
    s = [x for x in p(now) if x.kind == "scores"]
    assert len(s) == 1 and s[0].days == 1
    done = [e for e in EV]
    assert [x for x in p(now, events=[Event(e.event_id, e.commence, True) for e in done]) if x.kind == "scores"] == []
    assert [x for x in p(t(23, 2, 40)) if x.kind == "scores"] == []        # 4 h not yet passed for any game
    k = s[0].keys
    assert [x for x in p(now, k) if x.kind == "scores"] == []              # at most one per 8 h
    old = [Event("z", t(20, 12, 0), False)]                                # 2.8 days old: ask for 3 days
    assert [x for x in p(now, events=old) if x.kind == "scores"][0].days == 3


def test_events_refresh_hourly_and_is_free():
    tasks = p(t(23, 5, 0), events=[])
    assert [x.kind for x in tasks] == ["events"]
    assert tasks[0].keys[0] == ("oa_events", bucket(t(23, 5, 0), 60))


def test_worst_day_fits_the_daily_cap_and_a_month_fits_the_monthly_cap():
    c = limits()["odds"]["the_odds_api"]
    busy_day = c["cost_per_call"] * (1 + 3) + c["scores_cost"]            # morning + 3 closings + results
    assert busy_day <= c["our_daily_cap"]
    typical = c["cost_per_call"] * (1 + 2.5) * 30 + c["scores_cost"] * 30   # 2.5 clusters a day
    assert typical <= c["our_monthly_cap"]
