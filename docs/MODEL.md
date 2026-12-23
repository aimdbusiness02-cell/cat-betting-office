# Phase 2 model: validation notes (written before the code, per the project rules)

## Baseline: opponent-adjusted team strength
- **Response:** margin m = home points - away points. Units: points. Positive = home team won by that much.
- **Model:** m = beta * H + theta_home - theta_away + e. H = 1 for a true home game, 0 at a neutral site (no home-court term).
  theta is a team strength in points per game against an average team (positive = better). beta is the home-court advantage in points.
- **Identifiability:** only theta differences matter, so the ridge penalty (lambda * sum theta^2) fixes the average strength at zero. beta is not penalised.
- **Time weights:** w = 0.5 ^ (age_days / halflife). Both lambda and halflife are chosen by walk-forward tuning on the two oldest seasons only (2023-24, 2024-25) and then frozen. They are never tuned on the evaluation seasons.
- **Leakage rule:** a prediction for date D uses only games dated strictly before D (Eastern date). A test enforces it.
- **Noise:** e ~ Normal(0, sigma^2), independent across games. sigma is estimated from out-of-sample walk-forward errors, not from in-sample residuals (which are too small). No sigma is assumed in advance.
- **Probabilities (margins are whole points, so a 0.5 continuity correction is used):**
  - Home side at handicap line L (L = -3.5 means home gives 3.5): home covers when m + L > 0. With t = -L:
    half-point line: P(win) = 1 - Phi((t - mu) / sigma), no push.
    whole-number line: P(win) = 1 - Phi((t + 0.5 - mu) / sigma), P(push) = Phi((t + 0.5 - mu) / sigma) - Phi((t - 0.5 - mu) / sigma).
  - Moneyline: the same with t = 0, tie mass removed (no NBA ties), so P(home) + P(away) = 1.
- **Uncertainty:** the standard error of mu from parameter uncertainty only (ridge sandwich covariance). It excludes model misspecification, so intervals built from it are optimistic and are labelled that way.
- **Assumptions that can fail:** constant home advantage; no injury or rest information; no change in team strength within the half-life window beyond the weights; normal noise (checked in the next step against the residuals).

## Totals (later step)
Total T = home + away points. T = c + tau_home + tau_away + e with a ridge penalty on tau. Same leakage rule and walk-forward tuning. Added after margin/moneyline/spread are tested.

## Kelly with pushes (used in the bankroll step, derived now)
Decimal odds d, b = d - 1. Win probability p, lose probability q, push probability r (stake returned), p + q + r = 1.
Growth rate g(f) = p ln(1 + f b) + q ln(1 - f). Setting g'(f) = 0 gives f* = (p b - q) / (b (p + q)). It is zero when p b <= q. We stake quarter-Kelly, capped at 2% of the bankroll per bet and 5% per day (decision 6).

## What is NOT assumed
No coefficient, sigma, lambda, halflife or edge is assumed. Each is measured and reported with its sample size.
