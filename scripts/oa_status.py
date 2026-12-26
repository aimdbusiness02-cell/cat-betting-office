"""Read-only status for the credit-limited odds source: credits, snapshots vs tip-off, results waiting, warnings."""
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
    print(f"Ticks in last 6 h: {len(ticks)} | longest gap: {max(gaps):.0f} min" if gaps else f"Ticks in last 6 h: {len(ticks)}")

    show("Credits", c.execute("""
        select coalesce(sum(units) filter (where day = (now() at time zone 'utc')::date),0),
               coalesce(sum(units) filter (where day >= date_trunc('month', now() at time zone 'utc')),0)
        from budget_daily where provider='the_odds_api'""").fetchall(),
        lambda r: f"used today={float(r[0]):.0f}  this month={float(r[1]):.0f}  (our cap 450, provider 500)")
    show("Last provider-reported balance", c.execute(
        "select fetched_at, credits_remaining from oa_snapshots order by fetched_at desc limit 1").fetchall(),
        lambda r: f"{r[0]:%m-%d %H:%MZ}: {float(r[1]):.0f} credits remaining" if r[1] is not None else "unknown")

    show("Snapshots, last 48 h", c.execute(
        "select snapshot_id, kind, fetched_at, credits_cost, n_events, n_lines from oa_snapshots "
        "where fetched_at > now() - interval '48 hours' order by fetched_at").fetchall(),
        lambda r: f"#{r[0]:<4d} {r[1]:8s} {r[2]:%m-%d %H:%MZ}  cost={float(r[3] or 0):.0f}  events={r[4]}  prices={r[5]}")

    show("Last snapshot before tip-off, games of the last 36 h", c.execute("""
        select e.home_team, e.away_team, e.commence_time, x.kind, x.fetched_at,
               extract(epoch from (e.commence_time - x.fetched_at))/60, e.completed, e.home_score, e.away_score
        from oa_events e left join lateral (
          select s.kind, s.fetched_at from oa_snapshots s
          where s.fetched_at < e.commence_time
            and exists (select 1 from oa_lines l where l.snapshot_id=s.snapshot_id and l.event_id=e.event_id)
          order by s.fetched_at desc limit 1) x on true
        where e.commence_time between now() - interval '36 hours' and now() order by e.commence_time""").fetchall(),
        lambda r: (f"{r[1]} @ {r[0]}  tip {r[2]:%m-%d %H:%MZ}  last price: {r[3]} {r[5]:.0f} min before tip"
                   + (f"  | final {r[7]}-{r[8]}" if r[6] else "  | result pending")) if r[3] else
        f"{r[1]} @ {r[0]}  tip {r[2]:%m-%d %H:%MZ}  NO PRICE BEFORE TIP" + (f"  | final {r[7]}-{r[8]}" if r[6] else ""))

    show("Results waiting (tip over 4 h ago, not completed)", c.execute(
        "select count(*) from oa_events where not completed and commence_time < now() - interval '4 hours' "
        "and commence_time > now() - interval '72 hours'").fetchall(), lambda r: f"{r[0]} games")

    show("Recent job runs", c.execute(
        "select job, window_key, status, started_at from job_runs where job <> 'tick' and job like 'oa_%' "
        "order by started_at desc limit 12").fetchall(),
        lambda r: f"{r[3]:%m-%d %H:%MZ} {r[0]:20s} {r[1]:26s} {r[2]}")

    show("Warnings and errors, last 24 h", c.execute(
        "select ts, severity, agent, message from events where severity in ('warn','error') "
        "and ts > now() - interval '24 hours' order by ts desc limit 8").fetchall(),
        lambda r: f"{r[0]:%m-%d %H:%MZ} {r[1]:5s} {r[2]}: {(r[3] or '')[:110]}")

    show("Paper bets by agent (control_* = pipeline check, not a strategy)", c.execute("""
        select agent, count(*), count(*) filter (where status='graded'), coalesce(sum(stake),0),
               coalesce(sum(profit),0), avg(clv), count(clv)
        from bets group by agent order by agent""").fetchall(),
        lambda r: (f"{r[0]:16s} bets={r[1]} graded={r[2]} staked={float(r[3]):.0f} profit={float(r[4]):+.2f}"
                   + (f"  avg CLV={float(r[5]) * 100:+.2f}% (n={r[6]})" if r[5] is not None else "  avg CLV: n/a")))

    try:
        show("Second feed (HoopsAPI), last 48 h: Pinnacle coverage is the number to watch", c.execute("""
            select s.snapshot_id, s.kind, s.fetched_at, s.n_games, s.n_lines,
                   count(distinct l.game_id) filter (where l.bookmaker='pinnacle'),
                   count(distinct l.bookmaker)
            from hp_snapshots s left join hp_lines l on l.snapshot_id = s.snapshot_id
            where s.fetched_at > now() - interval '48 hours' group by s.snapshot_id order by s.fetched_at""").fetchall(),
            lambda r: f"#{r[0]:<4d} {r[1]:8s} {r[2]:%m-%d %H:%MZ}  games={r[3]}  prices={r[4]}  books={r[6]}  pinnacle on {r[5]} of {r[3]} games")
        show("HoopsAPI requests used today (our cap 8, provider 10)", c.execute(
            "select coalesce(sum(units),0) from budget_daily where provider='hoopsapi' and day=(now() at time zone 'utc')::date"
        ).fetchall(), lambda r: f"{float(r[0]):.0f}")
    except Exception as e:  # noqa: BLE001  (tables missing until migration 0008 is applied)
        print("\n== Second feed (HoopsAPI): not available yet:", type(e).__name__)
    show("Bankroll", c.execute("select coalesce(sum(amount),0) from bankroll_ledger").fetchall(),
         lambda r: f"{float(r[0]):.2f} pesos")
