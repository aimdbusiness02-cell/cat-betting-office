"""Scheduler logic with a simulated clock. Games are synthetic test input."""
import datetime as dt

from office.core.config import sport
from office.jobs.planner import Game, bucket, plan

CFG = sport("nba")["tick"]
UTC = dt.timezone.utc


def t(day, hh, mm=0, month=12):
    return dt.datetime(2026, month, day, hh, mm, tzinfo=UTC)


# a December evening: tips at 00:00Z and 00:30Z on the 23rd (7:00 and 7:30 pm ET on the 22nd)
GAMES = [Game(t(23, 0, 0), "scheduled", dt.date(2026, 12, 22)),
         Game(t(23, 0, 30), "scheduled", dt.date(2026, 12, 22))]


def kinds(tasks):
    return [(x.kind, x.window) for x in tasks]


def p(now, done=(), games=GAMES, pending=False):
    return plan(now, games, set(done), CFG, stats_pending=pending)


def snaps(tasks, window):
    return [x for x in tasks if x.kind == "snapshot" and x.window == window]


def test_pretip_window_boundaries():
    assert snaps(p(t(22, 22, 50)), "pretip") == []                    # 70 min to first tip
    s = snaps(p(t(22, 23, 10)), "pretip")                              # 50 min to 00:00, 80 to 00:30
    assert len(s) == 1 and s[0].keys == (("snapshot:pretip", "2026-12-23T00:00Z"),)
    assert s[0].dates == (dt.date(2026, 12, 23),)                      # asks for the tip's UTC date
    assert snaps(p(t(22, 23, 35)), "pretip")[0].keys[0][1] == "2026-12-23T00:30Z"   # 55 min to 00:30


def test_pretip_for_second_tip_at_45_minutes():
    s = snaps(p(t(22, 23, 45)), "pretip")                              # 00:30 is 45 min away
    assert [k[1] for x in s for k in x.keys] == ["2026-12-23T00:30Z"]


def test_closing_window_and_both_clusters():
    assert snaps(p(t(22, 23, 45)), "closing") == []                   # 15 min: too early
    assert [k[1].split("#")[0] for x in snaps(p(t(22, 23, 52)), "closing") for k in x.keys] == ["2026-12-23T00:00Z"]
    assert snaps(p(t(22, 23, 59)), "closing") == []                   # 1 min before tip: too late
    both = snaps(p(t(23, 0, 22)), "closing")                          # first game already started, 8 min to 00:30
    assert [k[1].split("#")[0] for x in both for k in x.keys] == ["2026-12-23T00:30Z"]


def test_done_keys_prevent_repeats_within_a_tick_bucket_but_closing_repeats_next_bucket():
    first = snaps(p(t(22, 23, 52)), "closing")[0]
    assert snaps(p(t(22, 23, 52), first.keys), "closing") == []           # same 5-min bucket: done
    assert len(snaps(p(t(22, 23, 57), first.keys), "closing")) == 1       # next bucket, still before tip: again
    pre = snaps(p(t(22, 23, 10)), "pretip")[0]
    assert snaps(p(t(22, 23, 20), pre.keys), "pretip") == []              # pre-tip is once per tip time


def test_no_snapshots_after_tip_or_for_non_scheduled_games():
    assert snaps(p(t(23, 0, 5)), "closing") == [] and snaps(p(t(23, 0, 5)), "pretip") == []
    live = [Game(t(23, 0, 0), "live", dt.date(2026, 12, 22))]
    assert snaps(p(t(22, 23, 52), games=live), "closing") == []
    post = [Game(t(23, 0, 0), "postponed", dt.date(2026, 12, 22))]
    assert snaps(p(t(22, 23, 52), games=post), "closing") == []


def test_morning_snapshot_once_per_et_day_after_10am_et():
    assert snaps(p(t(22, 14, 0)), "morning") == []                    # 9:00 ET: too early
    m = snaps(p(t(22, 15, 5)), "morning")                              # 10:05 ET
    assert len(m) == 1 and m[0].keys == (("snapshot:morning", "2026-12-22"),)
    assert m[0].dates == (dt.date(2026, 12, 22), dt.date(2026, 12, 23))
    assert snaps(p(t(22, 15, 5), [("snapshot:morning", "2026-12-22")]), "morning") == []
    assert snaps(p(t(22, 15, 5), games=[]), "morning") == []          # no games today


def test_morning_respects_daylight_saving():
    # July (EDT, UTC-4): 10:05 ET is 14:05Z; at 13:30Z it is only 9:30 ET
    g = [Game(dt.datetime(2026, 7, 16, 0, 0, tzinfo=UTC), "scheduled", dt.date(2026, 7, 15))]
    cfg = CFG
    assert snaps(plan(dt.datetime(2026, 7, 15, 13, 30, tzinfo=UTC), g, set(), cfg, stats_pending=False), "morning") == []
    assert len(snaps(plan(dt.datetime(2026, 7, 15, 14, 5, tzinfo=UTC), g, set(), cfg, stats_pending=False), "morning")) == 1


def test_housekeeping_cadence_active_vs_idle():
    now = t(22, 20, 7)
    ks = {x.kind: x.keys[0][1] for x in p(now)}
    assert ks["schedule"] == bucket(now, 20) and ks["injuries"] == bucket(now, 60)
    idle = plan(now, [], set(), CFG, stats_pending=False)              # no games in view
    ks = {x.kind: x.keys[0][1] for x in idle}
    assert ks["schedule"] == bucket(now, 720) and ks["injuries"] == bucket(now, 360)
    # same bucket already done -> not due again; next bucket -> due
    done = {("schedule_sync", bucket(now, 20))}
    assert "schedule" not in [x.kind for x in p(now, done)]
    assert "schedule" in [x.kind for x in p(now + dt.timedelta(minutes=20), done)]


def test_results_only_when_pending():
    assert "results" not in [x.kind for x in p(t(22, 20, 7))]
    assert "results" in [x.kind for x in p(t(22, 20, 7), pending=True)]


def test_five_minute_grid_gets_last_snapshot_close_to_tip_and_never_repeats():
    done, taken = set(), []
    for minute in range(0, 95, 5):                                       # ticks 23:00:40 ... 00:30:40, each 40 s late
        now = t(22, 23, 0) + dt.timedelta(minutes=minute, seconds=40)
        for x in snaps(p(now, done), "closing"):
            for k in x.keys:
                assert k not in done
                done.add(k)
                taken.append((k[1].split("#")[0], now))
    by_tip = {}
    for tip, when in taken:
        by_tip.setdefault(tip, []).append(when)
    assert set(by_tip) == {"2026-12-23T00:00Z", "2026-12-23T00:30Z"}
    for tip, times in by_tip.items():
        tip_dt = dt.datetime.strptime(tip, "%Y-%m-%dT%H:%MZ").replace(tzinfo=UTC)
        assert len(times) == 2 and all(0 < (tip_dt - w).total_seconds() / 60 <= 10 for w in times)
        assert (tip_dt - max(times)).total_seconds() / 60 < 5            # last one lands within 5 min of tip


def test_a_dropped_tick_still_leaves_a_closing_snapshot():
    # the tick nearest the tip never fires; the earlier in-window tick must still produce one
    now = t(22, 23, 50) + dt.timedelta(seconds=40)
    assert len(snaps(p(now), "closing")) == 1


def test_bucket_is_stable_within_interval():
    assert bucket(t(22, 20, 1), 20) == bucket(t(22, 20, 19), 20) != bucket(t(22, 20, 20), 20)
