"""Read-only: compares the newest HoopsAPI snapshot with the nearest The Odds API snapshot (within 20 minutes).
Checks the two assumptions the second feed rests on: the same prices at the same book (FanDuel), and the sign of the
spread handicap. Also shows how Pinnacle's fair probability differs from the US-book consensus."""
import datetime as dt
import pathlib
import sys

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from office.betting import oa_close  # noqa: E402
from office.core.config import ROOT  # noqa: E402
from office.core.db import connect  # noqa: E402

CFG = yaml.safe_load((ROOT / "config" / "oddsapi.yaml").read_text(encoding="utf-8"))["settle"]


def lines_of(rows):
    return [{"bookmaker": r[0], "market": r[1], "side": r[2], "point": None if r[3] is None else float(r[3]),
             "price_decimal": float(r[4])} for r in rows]


with connect() as c:
    hp = c.execute("select snapshot_id, fetched_at, kind from hp_snapshots order by fetched_at desc limit 1").fetchone()
    if not hp:
        sys.exit("no HoopsAPI snapshot stored yet")
    oa = c.execute("select snapshot_id, fetched_at from oa_snapshots order by abs(extract(epoch from (fetched_at - %s))) limit 1",
                   (hp[1],)).fetchone()
    gap = abs((oa[1] - hp[1]).total_seconds()) / 60
    print(f"HoopsAPI snapshot #{hp[0]} ({hp[2]}) {hp[1]:%m-%d %H:%MZ}  vs  Odds API snapshot #{oa[0]} {oa[1]:%m-%d %H:%MZ}  (gap {gap:.0f} min)")
    if gap > 20:
        print("NOTE: snapshots are more than 20 minutes apart; price differences may just be time")
    games = c.execute("select game_id, home_team, away_team, start_time from hp_games g where exists "
                      "(select 1 from hp_lines l where l.snapshot_id=%s and l.game_id=g.game_id) order by start_time", (hp[0],)).fetchall()
    for gid, home, away, start in games:
        ev = c.execute("select event_id, commence_time from oa_events where home_team=%s and away_team=%s "
                       "and abs(extract(epoch from (commence_time - %s))) < 3600", (home, away, start)).fetchone()
        print(f"\n{away} @ {home}  hoops start {start:%m-%d %H:%MZ}" + (f"  | odds-api scheduled {ev[1]:%H:%MZ}" if ev else "  | NO MATCH in The Odds API"))
        h = lines_of(c.execute("select bookmaker, market, side, point, price_decimal from hp_lines where snapshot_id=%s and game_id=%s", (hp[0], gid)).fetchall())
        books = sorted({x["bookmaker"] for x in h})
        print("  hoops books:", ", ".join(books))
        if not ev:
            continue
        o = lines_of(c.execute("select bookmaker, market, side, point, price_decimal from oa_lines where snapshot_id=%s and event_id=%s", (oa[0], ev[0])).fetchall())

        def pick(ls, book, market, side):
            return next((x for x in ls if x["bookmaker"] == book and x["market"] == market and x["side"] == side), None)
        for market, side in (("moneyline", "home"), ("moneyline", "away"), ("spread", "home"), ("total", "over")):
            a, b = pick(h, "fanduel", market, side), pick(o, "fanduel", market, side)
            if a and b:
                pa = "" if a["point"] is None else f" line {a['point']:+g}"
                pb = "" if b["point"] is None else f" line {b['point']:+g}"
                print(f"  fanduel {market:9s} {side:5s} hoops {a['price_decimal']:.3f}{pa}   odds-api {b['price_decimal']:.3f}{pb}")
        ref = oa_close.reference(o, "moneyline", CFG["consensus_books"], 2)
        pin = oa_close.reference(h, "moneyline", ["pinnacle"], 1)
        if ref and pin:
            print(f"  fair P(home): US-book consensus {ref['p']['home']:.3f}  |  pinnacle {pin['p']['home']:.3f}  "
                  f"(difference {pin['p']['home'] - ref['p']['home']:+.3f})")
        elif not pin:
            print("  pinnacle: not quoting this game on the free feed")
