# The desk: bettors and the risk officer (Phase 3 step 4)

Paper betting only. Nothing here claims an edge: every agent is measured by CLV and calibration against the market.

## Bettors
| Agent | Uses a view? | What it does | When it runs |
|---|---|---|---|
| `bettor_shopper` | no | best moneyline price among the 4 US books vs consensus fair probability (>= 1% and <= 8% edge) | after each morning snapshot (automatic) |
| `bettor_shopper_spread` | no | same, spreads, only prices AT the consensus line | same |
| `bettor_shopper_total` | no | same, totals, only prices AT the consensus line | same |
| `bettor_sides` | yes | acts only on a desk meeting that ended `approved`; bets the best moneyline price at the shifted probability | manually: `python scripts\run_desk.py --place` |
| `control_coin` | no | pipeline check, flat 10 pesos, excluded from the gates | automatic |

Not built, on purpose: a "contrarian" bettor and a view-driven totals bettor. Our own test (decision 33) found no evidence
that fading market moves or reading totals beats the closing price, so there is nothing for them to act on. They can be
added when the value-add test (step 5) shows a reason.

## Risk officer (`risk.py`, plain rules)
It can only veto or shrink a stake, never enlarge one. Real bettors only (control bets bypass it).
1. Kill switch: no new bets while bankroll < 80% of the start.
2. Never hold both sides of the same market of one game.
3. Open stakes on one game (all agents, all markets) <= 3% of bankroll.
4. Open stakes overall <= 10% of bankroll.
Per-bet (2%) and per-day (5%) caps stay in `kelly.py`. Numbers: `config/oddsapi.yaml`, `risk:` block (initial, untuned).

## Honest expectations
- With a zero shift the books' margin makes every bet negative, so `bettor_sides` will rarely bet.
- The shopper family bets only on stale or off-market prices. CLV for the shopper family is mostly a price effect; report it
  separately from any model-based agent before using it for a gate decision.
- Same-line shopping only: comparing prices across different lines needs a points-to-probability model, which we do not have.
