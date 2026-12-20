# Decisions log

Format: decision, who decided, date, revisit trigger.

## 2026-12-19 (Phase 0)

| # | Decision | By | Revisit when |
|---|---|---|---|
| 1 | Compute = GitHub Actions scheduled jobs, private repo | user (private), Claude (jobs) | Actions minutes run short (private cap 2,000/month) |
| 2 | DB = Supabase free; Neon free is fallback | Claude | DB nears 500 MB |
| 3 | Front end = Vite + TS + Phaser on Cloudflare Pages | project brief | - |
| 4 | Cloud data sources = nba_api live module (cdn.nba.com) + ESPN public JSON; stats.nba.com only from the user's Windows PC for backfill | Claude, from probe results | A source starts returning 403/timeouts (SourceRouter falls back) |
| 5 | Markets = moneyline, spread, total; other basic markets later | user | after Phase 2 |
| 6 | Paper bankroll = 10,000 pesos, quarter-Kelly, max 2% per bet (200), max 5% per day (500) | user | after 300 graded bets |
| 7 | Odds source = TheRundown free primary candidate, The Odds API free as second source; final pick after measuring data-point cost per NBA call in Phase 1 | Claude | Phase 1 measurement |
| 8 | CLV reference = de-vigged consensus of available US books at the `closing` snapshot (primary); same-book close (secondary). Report both. Closing is up to ~5 min stale on TheRundown free. | Claude (user: "do what's good") | a sharp book becomes available free |
| 9 | Historical odds: used only to validate the model against the market (calibration, ATS), never to fill our own CLV history. Folder `data/external/odds_history/`, git-ignored (licences unverified). | Claude | after sources are downloaded and checked |
| 10 | Calibration gate (see below) | Claude (user: "think what is best for later") | after first 1,000 predictions |
| 11 | Office is LIVE during job windows and REPLAY (badged) between them | Claude (user: "do what's best") | Phase 4/5 |

### Calibration gate (decision 10)
ECE on 300 bets is too noisy to gate on. Instead:
- Evaluate calibration on ALL model predictions (every game x market side, a few thousand within ~2 months), not only on placed bets.
- Gate: logistic-recalibration slope with 95% CI; point estimate within 0.8-1.2 and CI must include 1.0.
- Gate: log loss of the model is not worse than the de-vigged market closing probability by more than a margin set after seeing the first 1,000 predictions (no margin is assumed today).
- ECE is reported with a bootstrap CI but is not a gate.
- CLV: the brief's gate is "positive average CLV". Recommended stricter reading: bootstrap 95% lower bound > 0. Both are reported; the stricter one is advisory until you approve it.
All thresholds live in `config/gates.yaml` when built, not in code.

## Open items
- Measure TheRundown `X-Datapoints` cost per NBA call (Phase 1, first task).
- Inspect nba_api live `Odds` feed: which books/markets, whether it is stable and allowed for our use.
- Download and check historical odds sources (see chat for candidates); none verified yet.
