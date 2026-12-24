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
| 22 | External timer: cron-job.org (free, 1-minute minimum) POSTs a `workflow_dispatch` to `tick.yml` every 5 min, 22:00-14:59 Asia/Manila (= 14:00-06:59 UTC); GitHub cron stays as a backup. Token is fine-grained, this repo only, Actions read+write only; it lives only in the timer's header and expires 2027-01-21 (renew before). Before: 2 of 5 tip times had a closing snapshot in T-10..T-2 (2026-12-21 slate). After: 3 of 3 (2026-12-22 slate, closing snapshots at 10 and 5 min before tip). The cron-job.org card requirement was unverified (one listing says yes, others no); none was asked at signup. | user, Claude | keep watching status.py |
| 23 | `tick` links new odds lines to games after every snapshot (database only, no budget), and fills `game_id` on later snapshots of already-linked events (first version missed those; found 2026-12-23, 280 lines repaired, DB test added). Provider spelling 'Trailblazers' is mapped to 'Trail Blazers'; unmatched events are repaired with `scripts/repair_unmatched_events.py`. | Claude | - |
| 24 | DATA TERMS FINDING (2026-12-23). NBA.com Terms Section 9: NBA statistics only for news or private non-commercial use, with credit; barred in connection with gambling (including legal), and for any comprehensive, regularly updated stats database without consent. Our games/team-stats tables came from stats.nba.com and cdn.nba.com, so they conflict. Phase 0 checked rate limits but not these terms. User chose: move to terms-clean sources. Not legal advice. | user (chose), Claude (found) | replacement sources verified |
| 25 | TheRundown free plan: personal/internal use only, no display to end users, and Data may be cached/stored only for real-time behaviour and no more than 24 hours; only Ultra and above may keep history (docs.therundown.io/licensing-and-attribution). Our permanent storage of its snapshots from 2026-12-20 conflicts. Plan: stop storing it beyond 24 h and purge older rows; use it only as a short-lived real-time source. | Claude | after purge job exists |
| 26 | The Odds API terms (updated 2026-08-31) permit storing data indefinitely, displaying it, and use in research; only reselling as a raw feed is prohibited. Free plan is 500 credits/month (3 per NBA call with 3 markets, 1 region), so it becomes the odds-history source with a much smaller snapshot budget. Historical results: CC BY 4.0 Mendeley dataset (NBA 2021-2026, moneyline closing no-vig probabilities and scores) is a candidate, not yet downloaded or checked. | Claude | credits and scores endpoint verified |

| 27 | 2026-12-24: project renamed "CB Office" (repo `cb-office`, docs updated); `docs/COMPLIANCE.md` holds the standing rules and the data-source register; collection paused (cron-job.org job and `tick` workflow disabled by the user). Rename does not change legal obligations. Not legal advice. | user, Claude | before Telegram, real money or public posting |
| 28 | Market comparison (2026-12-24), CC BY 4.0 Mendeley dataset (5,897 games, 2021-10-19 to 2026-03-13, moneyline close only, 0 rows dropped, 30 teams). Params tuned on 2021-22 and 2022-23 only (lambda 10, halflife 60, sigma 11.9), frozen, tested on 2023-24 to 2025-26 (n=3,447). Log loss: model 0.6140, market 0.5859, home-rate 0.6896. Market better in every season (gain -0.0281, t=-7.9). Blend fitted on 2023-24 and 2024-25: model weight -0.08 (se 0.12), market 1.13 (se 0.10); test 2025-26 blend gain -0.0003 (se 0.0012). Conclusion: the team-strength model adds nothing to the closing market; no edge is claimed. | measured | model gains injuries/rest/other information and is re-tested |

| 29 | 2026-12-24: odds source is The Odds API only (free, 500 credits/month). Costs verified from x-requests-last: sports 0, events 0, scores 2, odds 3 markets 3. Scheduler `oa_tick` (tick.yml): morning snapshot once per ET game day after 10:00 ET, ONE closing call per tip cluster 3-11 min before the first tip (tips within 10 min share a call), results only when a finished game is waiting, schedule hourly (free). Caps 450/month, 20/day (Christmas has 5 clusters). Tables `oa_events/oa_snapshots/oa_lines`; in-play prices are never stored. TheRundown and NBA.com collection are retired (tick.yml no longer runs them); their old rows remain until the user decides the purge. | Claude, user | after the first game-day check |
| 30 | Closing reference: average of two-way de-vigged probabilities of DraftKings, FanDuel, BetMGM, BetRivers at the most common line, at least 2 books quoting both sides; the snapshot must be at most 15 min old at tip; if the closing line differs from the bet line there is no CLV (stored with the reason). Bets store `event_id`. Grading is automatic from completed events. | Claude | CLV audit |
| 31 | `control_coin` bettor: pipeline check, not a strategy. Coin-flip moneyline side at FanDuel's price, flat 10 pesos, after each morning snapshot; excluded from the gate numbers (summary scope 'real'). Its average CLV should be about minus half FanDuel's margin; near zero or positive would mean a bug. | Claude | after about 50 control bets |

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
- Download and check historical odds sources (candidates in chat); none verified yet.
- Avoid fetching the same odds twice when a pre-tip and a closing window fall in the same tick (snapshots #4 and #5 on 2026-12-21 were identical, 158 units wasted).
- Renew the GitHub timer token before 2027-01-21.
- Purge decision (NBA.com tables, TheRundown rows older than 24 h): asked twice, not answered; nothing deleted.
- Confirm the cron-job.org job is enabled (the 204 test run only proves the workflow dispatch works).
- Check game day 2026-12-25/26 with `scripts/oa_status.py`: a price 3-11 min before each tip, closing values, grading, control bettor CLV.
- After decision 28: choose the direction (market as baseline, better information such as injuries/rest, or infrastructure first).
- Terms-clean data layer (decisions 24-26): replace NBA.com and unofficial ESPN feeds for schedule, results, injuries; verify The Odds API scores endpoint cost; check the Mendeley dataset; pause or limit scheduled collection until then.