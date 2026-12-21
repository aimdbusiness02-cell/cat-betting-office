"""Read-only: show every book's moneyline/spread for events that fail the favorite-vs-spread check."""
from office.core.db import connect

BAD = """
select distinct hm.snapshot_id, hm.provider_event_id
from odds_lines hm
join odds_lines am on am.snapshot_id=hm.snapshot_id and am.provider_event_id=hm.provider_event_id
     and am.book=hm.book and am.market='h2h' and am.side='away'
join odds_lines sp on sp.snapshot_id=hm.snapshot_id and sp.provider_event_id=hm.provider_event_id
     and sp.book=hm.book and sp.market='spreads' and sp.side='home'
where hm.market='h2h' and hm.side='home'
  and ((hm.price_decimal < am.price_decimal and sp.line > 0)
    or (hm.price_decimal > am.price_decimal and sp.line < 0))
"""
with connect() as conn:
    for snap, eid in conn.execute(BAD).fetchall():
        pe = conn.execute("select away_name, home_name, event_date_utc, status from provider_events "
                          "where provider_event_id=%s", (eid,)).fetchone()
        print(f"\nsnapshot {snap}  {pe[0]} @ {pe[1]}  tip {pe[2]}  status {pe[3]}")
        rows = conn.execute("""
          select book, market, side, line, price_american, provider_last_update
          from odds_lines where snapshot_id=%s and provider_event_id=%s
          order by market, book, side""", (snap, eid)).fetchall()
        for r in rows:
            print(f"  {r[1]:8s} {r[0]:11s} {r[2]:5s} line={r[3]!s:7s} price={r[4]:5d}  upd={r[5]}")
