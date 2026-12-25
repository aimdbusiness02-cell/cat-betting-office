"""Day-1 diagnostic (read-only): did the shopper run, and did tip times move after the closing plan was made?"""
from office.core.db import connect

with connect() as c:
    print("== oa_odds job details (what the morning/closing runs reported)")
    for r in c.execute("select window_key, status, finished_at, detail from job_runs where job='oa_odds' order by finished_at").fetchall():
        print("  ", r[0], r[1], f"{r[2]:%m-%d %H:%MZ}", str(r[3])[:400])
    print("\n== all paper bets")
    for r in c.execute("select agent, placed_at, side, decimal_odds, stake, status, clv, odds_source, home_team, away_team "
                       "from bets order by placed_at, bet_id").fetchall():
        print("  ", r[0], f"{r[1]:%m-%d %H:%MZ}", r[2], r[3], r[4], r[5], None if r[6] is None else f"clv={float(r[6]):+.3f}", r[7], r[8], "v", r[9])
    print("\n== events: tip time as stored now")
    for r in c.execute("select home_team, away_team, commence_time, completed from oa_events "
                       "where commence_time > now() - interval '30 hours' order by commence_time").fetchall():
        print("  ", f"{r[2]:%m-%d %H:%MZ}", r[0], "v", r[1], "completed" if r[3] else "")
    print("\n== morning snapshot: best price vs consensus edge per event (what the shopper saw)")
    from office.betting import shopper as sh, oa_close
    import yaml, pathlib
    cfg = yaml.safe_load(pathlib.Path("config/oddsapi.yaml").read_text(encoding="utf-8"))
    sid = c.execute("select snapshot_id from oa_snapshots where kind='morning' order by fetched_at desc limit 1").fetchone()[0]
    for ev in c.execute("select event_id, home_team, away_team from oa_events e where exists "
                        "(select 1 from oa_lines l where l.snapshot_id=%s and l.event_id=e.event_id)", (sid,)).fetchall():
        rows = c.execute("select bookmaker, market, side, point, price_decimal from oa_lines where snapshot_id=%s and event_id=%s", (sid, ev[0])).fetchall()
        lines = [{"bookmaker": r[0], "market": r[1], "side": r[2], "point": None if r[3] is None else float(r[3]),
                  "price_decimal": float(r[4])} for r in rows]
        ref = oa_close.reference(lines, "moneyline", cfg["settle"]["consensus_books"], 2)
        best = sh.best_prices(lines, cfg["shopper"]["shopping_books"])
        if not ref or not best:
            print("  ", ev[1], "v", ev[2], "no consensus"); continue
        e = {s: best[s][0] * ref["p"][s] - 1 for s in best}
        print("  ", ev[1], "v", ev[2], " ".join(f"{s}: best {best[s][0]:.2f}@{best[s][1]} edge {e[s]:+.2%}" for s in e))