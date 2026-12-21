"""Read-only status report: scheduler health, snapshots vs tip-off, budget, recent warnings."""
from office.core.db import connect


def show(title, rows, fmt):
    print(f"\n== {title}")
    if not rows:
        print("   (none)")
    for r in rows:
        print("  ", fmt(r))


with connect() as c:
    hb = c.execute("select finished_at, extract(epoch from (now()-finished_at))/60 from job_runs "
                   "where job='tick' order by finished_at desc limit 1").fetchone()
    print("Last tick:", f"{hb[0]:%Y-%m-%d %H:%MZ} ({hb[1]:.0f} min ago)" if hb else "none yet")

    ticks = [r[0] for r in c.execute("select finished_at from job_runs where job='tick' "
                                     "and finished_at > now() - interval '6 hours' order by finished_at")]
    gaps = [(b - a).total_seconds() / 60 for a, b in zip(ticks, ticks[1:])]
    print(f"Ticks in last 6 h: {len(ticks)} | longest gap: {max(gaps):.0f} min" if gaps else
          f"Ticks in last 6 h: {len(ticks)}")
    print("Gaps over 8 min:", [f"{g:.0f}" for g in gaps if g > 8] or "none")

    show("Recent job runs", c.execute(
        "select job, window_key, status, started_at, finished_at from job_runs where job <> 'tick' "
        "order by started_at desc limit 14").fetchall(),
        lambda r: f"{r[3]:%m-%d %H:%MZ} {r[0]:22s} {r[1]:28s} {r[2]}")

    show("Odds snapshots, last 24 h", c.execute(
        "select s.snapshot_id, s.snapshot_window, s.taken_at, s.request_units, "
        "(select count(*) from odds_lines o where o.snapshot_id=s.snapshot_id) "
        "from odds_snapshots s where s.taken_at > now() - interval '24 hours' order by s.taken_at").fetchall(),
        lambda r: f"#{r[0]:<4d} {r[1]:8s} {r[2]:%m-%d %H:%MZ}  units={float(r[3] or 0):.0f}  lines={r[4]}")

    show("Last snapshot before tip-off, games of the last 24 h", c.execute("""
        select g.game_id, g.tipoff_utc, x.snapshot_window, x.taken_at,
               extract(epoch from (g.tipoff_utc - x.taken_at))/60
        from games g left join lateral (
          select s.snapshot_window, s.taken_at from odds_snapshots s
          where s.taken_at < g.tipoff_utc
            and exists (select 1 from odds_lines o where o.snapshot_id=s.snapshot_id and o.game_id=g.game_id)
          order by s.taken_at desc limit 1) x on true
        where g.tipoff_utc between now() - interval '24 hours' and now() order by g.tipoff_utc""").fetchall(),
        lambda r: (f"{r[0]} tip {r[1]:%m-%d %H:%MZ}  last snapshot: {r[2]} {r[4]:.0f} min before tip "
                   f"(market ~{r[4] + 5:.0f} min before, provider delay 5)") if r[2] else
        f"{r[0]} tip {r[1]:%m-%d %H:%MZ}  NO SNAPSHOT BEFORE TIP")

    show("Budget (units used)", c.execute("""
        select provider, coalesce(sum(units) filter (where day = (now() at time zone 'utc')::date),0),
               coalesce(sum(units) filter (where day >= date_trunc('month', now() at time zone 'utc')),0),
               coalesce(sum(calls) filter (where day = (now() at time zone 'utc')::date),0)
        from budget_daily group by provider order by provider""").fetchall(),
        lambda r: f"{r[0]:12s} today={float(r[1]):.0f} (calls {r[3]})  this month={float(r[2]):.0f}")

    show("Warnings and errors, last 24 h", c.execute(
        "select ts, severity, agent, message from events where severity in ('warn','error') "
        "and ts > now() - interval '24 hours' order by ts desc limit 8").fetchall(),
        lambda r: f"{r[0]:%m-%d %H:%MZ} {r[1]:5s} {r[2]}: {(r[3] or '')[:110]}")
