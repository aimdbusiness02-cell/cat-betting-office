# Decisions log

Format: decision, who decided, date, revisit trigger.

## 2026-12-19 (Phase 0)

| # | Decision | By | Revisit when |
|---|---|---|---|
| 1 | Compute = GitHub Actions scheduled jobs. Repo was private in Phase 0; made public 2026-12-21 (decision 13) | user (private, then public), Claude (jobs) | Actions terms change |
| 2 | DB = Supabase free; Neon free is fallback | Claude | DB nears 500 MB |
| 3 | Front end = Vite + TS + Phaser on Cloudflare Pages | project brief | - |
| 4 | Cloud data sources = nba_api live module (cdn.nba.com) + ESPN public JSON; stats.nba.com only from the user's Windows PC for backfill | Claude, from probe results | A source starts returning 403/timeouts (SourceRouter falls back) |
| 5 | Markets = moneyline, spread, total; other basic markets later | user | after Phase 2 |
| 6 | Paper bankroll = 10,000 pesos, quarter-Kelly, max 2% per bet (200), max 5% per day (500) | user | after 300 graded bets |
| 7 | Odds source = TheRundown free primary, The Odds API free as second source / cross-check. Measured 2026-12-20 (decision 14) | Claude | provider changes terms |
| 8 | CLV reference = de-vigged consensus of available US books at the `closing` snapshot (primary); same-book close (secondary). Report both. Closing is up to ~5 min stale on TheRundown free. Pinnacle is NOT available on TheRundown free, so the consensus is DraftKings + BetMGM + FanDuel (decisions 14, 20). | Claude (user: "do what's good") | a sharp book becomes available free |
| 9 | Historical odds: used only to validate the model against the market (calibration, ATS), never to fill our own CLV history. Folder `data/external/odds_history/`, git-ignored (licences unverified). | Claude | after sources are downloaded and checked |
| 10 | Calibration gate (see below) | Claude (user: "think what is best for later") | after first 1,000 predictions |
| 11 | Office is LIVE during job windows and REPLAY (badged) between them | Claude (user: "do what's best") | Phase 4/5 |

## 2026-12-21 (Phase 1)

| # | Decision | By | Revisit when |
|---|---|---|---|
| 12 | Odds are shown in DECIMAL format in the final product (bet slips, dashboard, Telegram, reports). The provider's American price is kept only in raw `odds_lines` next to `price_decimal`. | user | - |
| 13 | Repo is PUBLIC: unlimited free Actions minutes (private cap of 2,000/month was too tight for a 5-minute tick). Rules: keys only in `.env` and GitHub secrets; `data/` and build artifacts never committed (guard tests in `tests/test_repo_hygiene.py`); history was scrubbed twice on 2026-12-21 after a `.gitignore` slip (`node_modules/data/` on one line). Commit author email is visible in history. Public repos have scheduled workflows switched off after 60 days without activity. | user (chose public), Claude | before Telegram or any real money; decide what logs may print |
| 14 | Measured 2026-12-20. TheRundown free: books returned = DraftKings (19), BetMGM (22), FanDuel (23); Pinnacle (3) NOT returned; data delay 300 s; cost per call is the `x-datapoints` header (96-102 for a 5-event day, about 20 per event); limits 20,000/day and 200,000/month, resetting at UTC midnight and on the 1st. The Odds API: 3 credits per NBA call (3 markets, 1 region), 9 books incl. LowVig and BetOnline, 500/month. | measured | provider changes terms |
| 15 | Closing-line rule: a snapshot on EVERY tick inside T-10..T-2 min before tip; the last snapshot before tip is the closing reference, its offset is recorded (market age is about offset + 5 min delay). Pre-tip once per tip time at T-60..T-30; morning once per ET date after 10:00 ET. Each call asks only for the UTC dates it needs. CLV is never filled from other snapshots. | Claude | after the first week of live data |
| 16 | Scheduler: a pure planner decides what is due; each task claims a `(job, window_key)` row in `job_runs` (idempotent, retried on failure, reclaimed after 15 min); a heartbeat row is written per tick. MEASURED 2026-12-22: GitHub cron every 5 min actually ran every 38-98 min (6-8 ticks per 6 h) on this new public repo; the first morning snapshot was about 30 min late. Superseded in part by decision 22. | Claude | see decision 22 |
| 17 | Neutral-site games are kept with `neutral_site = true` (both rows say '@' in LeagueGameLog; the schedule has `isNeutral`). Home team is arbitrary for those; the model applies no home-court advantage. | Claude | - |
| 18 | Injuries: ESPN list stored as append-only observations stamped with OUR fetch time; only changes are written; a player who drops off the list gets a 'Removed' row; free-text commentary is not stored. | Claude | Phase 3 injury scout needs richer data |
| 19 | Box scores: the cloud uses the NBA live feed (matched by team id; points must equal the stored score). The PC backfill compares against live-feed rows before overwriting them and reports differences. | Claude | difference rate known |
| 20 | Consensus de-vig uses only books quoting BOTH sides of a market; the number of books used is stored with each consensus. Coverage measured 2026-12-20 over 10 games: DraftKings 16/20 moneyline sides, BetMGM 18/20, FanDuel 20/20. | Claude | - |
| 21 | Data-quality tests are part of the suite (stat rows per game, ties, possession range, odds overround, mirror-image spreads, favourite vs spread sign for spreads of 3+ points). Near pick'em disagreement between a book's moneyline and spread is legitimate (seen OKC@ATL 2026-12-20, FanDuel). | Claude | - |
| 22 | External timer: cron-job.org (free, 1-minute minimum) POSTs a `workflow_dispatch` to `tick.yml` every 5 min, 22:00-14:59 Asia/Manila (= 14:00-06:59 UTC); GitHub cron stays as a backup. The token is fine-grained, limited to this repo, Actions read+write only; it lives only in the timer's header and expires 2027-01-21 (renew before). Before: 2 of 5 tip times had a closing snapshot in T-10..T-2 (2026-12-21 slate). cron-job.org card requirement was unverified (one listing says yes, others no); none was asked at signup. | user, Claude | status.py shows about 70 ticks per 6 h and a closing snapshot for every tip time |
| 23 | `tick` links new odds lines to games after every snapshot (database only, no budget). Before this fix the scheduler's lines had no game_id (found 2026-12-22). Team names are matched by trailing words with the provider spelling 'Trailblazers' mapped to 'Trail Blazers'; unmatched events are repaired with `scripts/repair_unmatched_events.py`. | Claude | - |

### Calibration gate (decision 10)
ECE on 300 bets is too noisy to gate on. Instead:
- Evaluate calibration on ALL model predictions (every game x market side, a few thousand within ~2 months), not only on placed bets.
- Gate: logistic-recalibration slope with 95% CI; point estimate within 0.8-1.2 and CI must include 1.0.
- Gate: log loss of the model is not worse than the de-vigged market closing probability by more than a margin set after seeing the first 1,000 predictions (no margin is assumed today).
- ECE is reported with a bootstrap CI but is not a gate.
- CLV: the brief's gate is "positive average CLV". Recommended stricter reading: bootstrap 95% lower bound > 0. Both are reported; the stricter one is advisory until you approve it.
All thresholds live in `config/gates.yaml` when built, not in code.

## Open items
- Validate the first live game-day cycle (`python scripts/status.py`): snapshots before tip, cron gaps, budget used.
- Re-measure TheRundown cost on a full live slate (a 5-event day cost about 100 points; a 10-event slate is estimated at about 200).
- nba_api live `Odds` feed (seen 2026-12-21): decimal odds, books incl. FanDuel and Caliente (MX), opening odds and trends, 28 games, no timestamps seen. Evaluate as a free cross-check; terms of use not checked.
- Watchdog for a stalled scheduler (alert when the last tick is stale during game hours).
- Avoid fetching the same odds twice when a pre-tip and a closing window fall in the same tick (snapshots #4 and #5 on 2026-12-21 were identical, 158 units wasted).
- Renew the GitHub timer token before 2027-01-21.
- Download and check historical odds sources (candidates in chat); none verified yet.
