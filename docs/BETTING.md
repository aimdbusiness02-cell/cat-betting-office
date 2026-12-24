# CB Office: betting maths (validated before coding)

Paper betting only. All odds are DECIMAL (d > 1). Stakes are in pesos. b = d - 1 is the profit per unit staked.

## 1. Stake size (fractional Kelly with pushes)
Win probability p, lose probability q, push probability r (stake returned), p + q + r = 1.
Growth rate g(f) = p ln(1 + f b) + q ln(1 - f). g'(f) = pb/(1+fb) - q/(1-f) = 0  =>  f* = (p b - q) / (b (p + q)).
Sanity: r = 0, p + q = 1 gives the textbook (p b - q)/b. f* <= 0 means no bet. Units: f is a fraction of the bankroll.
Stake = bankroll x min(kelly_fraction x f*, max_bet_fraction), then limited by what is left of the daily cap
(max_day_fraction x bankroll at the start of the day, minus stakes already placed that day), rounded DOWN to whole
cents, and skipped if below the minimum stake. Defaults (decision 6): quarter-Kelly, 2% per bet, 5% per day.

## 2. Grading (final score only; margin m = home - away, total T = home + away)
- Moneyline: the side that won wins; a tied final score is a data error (NBA has no ties) and is refused.
- Spread, side handicap h: bet score = (own margin) + h. > 0 win, = 0 push, < 0 lose. (Home own margin = m, away = -m.)
- Total, line L: Over wins if T > L, Under wins if T < L, T = L is a push. Half-point lines cannot push.
- Profit: win = stake x (d - 1); push = 0; lose = -stake. A game that is not final is never graded.

## 3. Closing-line value (CLV)
De-vig (two-way, proportional): fair probability p_i = (1/d_i) / sum_j (1/d_j) over the two sides of the SAME market and line.
With p_c = fair closing probability of the side we bet and d the decimal odds we got:
    CLV = d x p_c - 1     (expected return per unit staked, judged at the closing price; > 0 means we beat the close)
It is identical to d / d_fair_close - 1 with d_fair_close = 1 / p_c.
Limits, stated plainly:
- The closing reference is the last snapshot before tip (about 4 min before; market about 9 min old on the free feed),
  not a true close.
- For spreads and totals the number only means something when the closing LINE equals the bet line. If the line moved,
  CLV is NOT computed (stored as null with the line move in points); it is never approximated.
- Push probability is ignored in the de-vig (2-way), which slightly overstates p_c for whole-number lines.
- Average CLV is reported as a simple mean and a stake-weighted mean, each with a bootstrap 95% interval.
  Gate (decision 10 / project rules): positive average CLV; the stricter reading is lower bound > 0.
