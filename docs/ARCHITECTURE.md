# Cat Betting Office: Phase 0 Architecture

Status: Phase 0 draft, 2026-12-19. Paper betting only. Free tiers only.
Every external limit below was checked on 2026-12-19 and must live in `config/limits.yaml` (with `source_url` and `verified_on`), never in code.

## 1. Decisions (summary)

| Topic | Decision | Why (short) |
|---|---|---|
| Compute | GitHub Actions scheduled jobs | Free, no card, no ops. Oracle VM free tier was halved in 2026 and reclaims idle VMs. |
| Database | Supabase Postgres (free) | Postgres + Realtime for the UI. Neon free is the fallback if we outgrow 500 MB. |
| Front end | Vite + TypeScript + Phaser on Cloudflare Pages | Unlimited bandwidth, 500 builds/mo. GitHub Pages is the fallback. |
| Stats source | Cloud: nba_api live module (cdn.nba.com: schedule, scoreboard, box scores) + ESPN public JSON (fallback, injuries). Home PC: stats.nba.com via nba_api for backfill only. | Measured 2026-12-19: stats.nba.com times out from GitHub runners but works from the PH home PC; ESPN and cdn.nba.com are the reverse. See section 3. |
| Odds source | Decide after Phase 0 probe: TheRundown free (primary candidate) vs The Odds API free (cross-check) | Odds API free = 500 credits/mo. Rundown free = 20,000 data points/day but 3 books and 5-min delay. |
| LLMs | Own gateway over Groq, Gemini, OpenRouter `:free`, Cloudflare Workers AI, then rule-based fallback | No single free tier can carry the load. Limits changed repeatedly in 2026. |
| History | Forward-only odds history (our own snapshots) | Free tiers have no historical odds. Never back-fill from current odds. |

## 2. Free-tier verification (2026-12-19)

Treat all numbers as perishable. Several moved in the last 6 weeks.

### Stats
| Source | Limit | Signup | Notes | Source URL |
|---|---|---|---|---|
| nba_api (wraps stats.nba.com + cdn.nba.com) | No key, no published quota; throttles rapid requests | none | PyPI says stats.nba.com does not respond to many cloud ranges (AWS, GCP, Azure, Colab). Live endpoints (ScoreBoard, BoxScore, PlayByPlay, Odds) come from cdn.nba.com. | pypi.org/project/nba-api |
| cdn.nba.com static JSON | none published | none | MEASURED: plain requests got 403 "Access Denied" from both GitHub and the PH home PC. From GitHub, nba_api's live module (it sends its own headers) worked: scoreboard, box scores (2024-25 and 2025-26 game 1, fields points/FGA/FTA/OREB/TOV present), season schedule JSON (177 game dates). From the PH home PC everything on cdn.nba.com is 403. Unofficial, can change. | github.com/swar/nba_api/issues/665 |
| BALLDONTLIE | Free: 5 req/min | free account + key | Free tier = basic endpoints only (teams, players, games). Stats/injuries/standings need ALL-STAR ($9.99/mo). Older "no key" claims are outdated. | nba.balldontlie.io |
| API-Ninjas | Free plan: current-season schedule, final scores, standings, rosters. Monthly call cap not found. | free key, no card | Commercial use not permitted on free. | api-ninjas.com/api/nba |
| ESPN public JSON | undocumented | none | MEASURED from GitHub: scoreboard by date (incl. 2025-01-15), per-game summary with team box stats, injuries (30 teams, 116 entries). 403 from the PH home PC. Unofficial. Injury freshness/quality not yet checked. | (probe 2026-12-19) |

### Odds
| Source | Free limit | Signup | Notes | Source URL |
|---|---|---|---|---|
| The Odds API | 500 credits/mo, resets on the 1st | email, no card | 1 credit per market per region per call. 3 markets x 1 region = 3 credits. Historical odds are paid only. Pinnacle/sharp books need the EU region (extra credits; verify). | the-odds-api.com |
| TheRundown | 20,000 data points/day, 200,000/mo, 1 req/s, hard cap | email, no card | DraftKings, FanDuel, BetMGM only. Pre-match, 5-minute delay. No history on free. Cost per NBA call unknown until measured (`X-Datapoints` header). | therundown.io/pricing/api, docs.therundown.io/rate-limits |
| OddsPapi | 250 requests/mo | email | Vendor claims 300+ books and historical odds. Vendor-only claim, unverified. Candidate for a one-off backtest set. | oddspapi.io/en/pricing |
| SportsGameOdds | 2,500 objects/mo, 10 req/min | email | Too small. | sportsgameodds.com |

### LLMs
| Provider | Free limit | Signup | Notes | Source URL |
|---|---|---|---|---|
| Groq | From 2026-12-14: 10 RPM, 100 RPD per model, 8,000 TPM, 200,000 TPD (gpt-oss-120b, qwen3.8-27b). Org-level. | email, no card | Cut from 30 RPM / 1,000 RPD by email announcement. Public docs may lag. Read `x-ratelimit-*` headers. | benchlm.ai/free-tier/groq, klymentiev.com/blog/groq-api-free-tier |
| Google Gemini | Not published. Measured: Flash 5 RPM / 20 RPD; Flash-Lite 15 RPM / 500 RPD. Per project, daily reset midnight Pacific. | Google account, no card | Free-tier prompts are used to improve Google products. Extra keys in one project do not add quota. | aiplug.work/en/blog/gemini-free-tier-limits, ai.google.dev/gemini-api/docs/pricing |
| OpenRouter | `:free` models: 20 RPM, 50 RPD. (1,000 RPD only after buying $10 credits. We stay at 50.) | email, no card | Failed attempts count toward the daily cap. Free model list rotates. | openrouter.ai/docs/api/reference/limits |
| Cloudflare Workers AI | 10,000 Neurons/day | Cloudflare account | Neurons, not requests. Small context windows on some models. | developers.cloudflare.com/workers-ai |
| Cerebras, Mistral, GitHub Models | Sources conflict (one says Cerebras is trial-only, Mistral API needs billing, GitHub Models retired 2026-07-30; others still list them) | n/a | Do not rely on these. Re-check at Phase 3. | agentpedia.codes/blog/best-free-llm-apis-2026 |
| Local small model (Ollama) | $0, your hardware | none | Not on Actions runners. Only on a home PC. Optional. | n/a |

Pooling = our own gateway (section 5). We will not create multiple accounts to multiply a free tier (limits are per org/project, and it breaks provider terms).

### Hosting
| Service | Free limit | Signup | Catch | Source URL |
|---|---|---|---|---|
| GitHub Actions | Public repo: free on standard runners. Private: 2,000 min/mo. | GitHub account | Cron is best-effort (delays happen). Public-repo scheduled workflows auto-disable after 60 days of no repo activity. | docs.github.com/en/billing/.../github-actions |
| Supabase | 500 MB DB, 2 active projects, 5 GB egress, shared CPU | email/GitHub, no card | Pauses after 1 week of inactivity. A daily job keeps it active. | supabase.com/pricing |
| Cloudflare Pages | Unlimited bandwidth, 500 builds/mo, 1 build at a time | Cloudflare account | 20-min build timeout. | developers.cloudflare.com/pages/platform/limits |
| Oracle Always Free | Ampere A1 now 1,500 OCPU-h + 9,000 GB-h/mo = 2 OCPU / 12 GB (halved June 2026). 2x AMD micro. | **card verification at signup** (general knowledge, confirm) | Idle VMs can be reclaimed (p95 CPU < 20% over 7 days). A1 capacity often unavailable. Oracle's IPs are datacenter IPs too. | docs.oracle.com/iaas/Content/FreeTier/resourceref.htm, linuxiac.com |
| Neon (fallback DB) | 1 GB/project, scale-to-zero | email | Compute-hour cap (100 CU-h). | neon.com/faqs/managed-postgres-databases-free-tier |

## 3. Risk: nba_api blocked from cloud IPs

Evidence
- nba_api's own PyPI page says stats.nba.com throttles rapid requests and does not respond to many cloud ranges.
- A GitHub-workflow timeout report exists (Stack Overflow mirror, 2022). A community comment says stats.nba.com also uses TLS fingerprinting; cdn.nba.com live endpoints are not protected.
- The GitHub runner's network measured as Amazon (AWS), US.

Measured 2026-12-19 (probe run from the PH home PC, ISP Converge ICT, and from a GitHub runner):
| Endpoint | Home PC | GitHub runner |
|---|---|---|
| stats.nba.com via nba_api LeagueGameLog | OK, 2,460 rows, 13-26 s | TIMEOUT (20 s) |
| cdn.nba.com via nba_api live (ScoreBoard, BoxScore, schedule JSON) | 403 | OK (12 games, box scores 2024-25 and 2025-26, 177 schedule dates) |
| cdn.nba.com raw requests, plain headers | 403 | 403 |
| ESPN scoreboard / summary / injuries | 403 | OK |
| nba_api live Odds | not tested | returns 24 entries; books/markets/usefulness unknown |
Caveats: one run each; single sample games for box scores; endpoints are unofficial and can change or block at any time.

Handling (in order)
1. Daily cloud pipeline uses nba_api's live module (cdn.nba.com): season schedule, scoreboard, per-game box scores (team box lines are enough for an opponent-adjusted baseline: points, FGA, FTA, OREB, TOV, possessions estimate). ESPN is the fallback source and the injury source.
2. Historical backfill and any stats.nba.com-only table runs on your PC (residential IP) from VS Code, pushing to Supabase. One-off, then weekly.
3. `SourceRouter` in code: each dataset has an ordered source list (cdn -> ESPN -> BALLDONTLIE free -> stats.nba.com). Failure marks the source degraded and the event stream shows it.
4. `NBA_API_PROXY` / paid proxies: not used (free proxies are unreliable and violate the free rule).
5. Home PC as a GitHub self-hosted runner: optional later, only if needed.
Data-quality rule: if a game has no box score from any source, it is excluded from fitting and logged, never imputed.

## 4. Scheduled jobs vs always-on VM

Recommendation: **scheduled jobs.**

Reasons
- Workload is bursty and light (about 10-15 games/day). A VM would be idle by Oracle's own definition and could be reclaimed.
- Oracle needs card verification, had its free CPU/RAM halved without a public announcement, and its IPs are datacenter IPs, so nba_api still would not work.
- Actions is free for public repos, no card, with logs and manual re-run built in.
- Stateless jobs plus the DB as the single source of truth forces clean design and survives provider changes.

Costs we accept
- Cron jitter and minimum 5-minute spacing. Mitigation: a `tick` job every 15-20 min decides what is due (idempotent via `job_runs`), so a late run still catches its window.
- 60-day inactivity disable on public repos. Mitigation: jobs commit a small heartbeat file weekly (or we click re-enable).
- Minutes: a private repo's 2,000 min/mo caps cadence (~1 min/tick x 3 ticks/h x 14 h x 30 = ~1,260 min). Public repo has no cap. (Open question 1.)
- "Live" office is replay-driven between runs (section 7).
Fallback if this fails: Oracle A1 at 2 OCPU/12 GB with a keepalive, accepting reclaim risk.

## 5. Components

```
GitHub Actions (cron "tick" every 15-20 min + nightly + manual)
   |  python -m office.jobs.<job>
   v
 Gateway (API Budget Officer) --> providers: odds | llm | stats
   |                                  ^ cache, budgets, fallback chain
   v
 Supabase Postgres  <--- agents write events ---> events table
   |  Realtime/REST (anon key, read-only views via RLS)
   v
 Cloudflare Pages: Vite + TS + Phaser office + side dashboard
```

Departments and who is code vs LLM
- Stats: collector (code), odds clerk (code), modeler (code).
- Research: injury scout (LLM, summarizes), analyst (LLM), skeptic (LLM).
- Bettors: sides, totals, contrarian (LLM reasoning over model output; they cannot bet without a model edge).
- Management: head of desk (LLM approval), risk officer (code limits), API budget officer (code gateway).
- Finance: bankroll manager (code, fractional Kelly + exposure caps).
- Records: bet recorder, grader, auditor (code).

### Jobs (all idempotent, keyed in `job_runs(job, window_key)`)
| Job | When | Does |
|---|---|---|
| ingest_schedule | daily | upsert games |
| odds_morning | ~morning ET | snapshot window `morning` |
| odds_pretip | tip-off waves (T-90 min) | snapshot window `pretip` |
| odds_closing | tip-off waves (T-5 min) | snapshot window `closing` |
| ingest_results | hourly after games | scores + box lines |
| model_fit | nightly | walk-forward refit, predictions for next day |
| research_bet | before each wave | research -> skeptic -> bettors -> head of desk -> finance |
| grade | after finals | grade bets, compute CLV, ledger |
| audit | nightly | invariants (ledger = bets, no orphan odds, leakage tests) |

Timing fact for you: NBA games are US evenings, so tip-offs land roughly 07:00-12:00 in Manila (UTC+8). Waves are computed from `tipoff_utc`, not a fixed clock.

## 6. Data model (Postgres)

All tables carry `sport text default 'nba'` so other sports plug in later. Timestamps are `timestamptz` (UTC).

```sql
teams(team_id text pk, sport, abbr, name)

games(game_id text pk, sport, season text, game_date_et date, tipoff_utc timestamptz,
      home_team_id, away_team_id, status text,  -- scheduled|live|final|postponed
      home_score int, away_score int, updated_at timestamptz)

game_team_stats(game_id, team_id, pts, fga, fta, oreb, tov, poss_est numeric, source text,
                primary key (game_id, team_id))

injuries(injury_id bigserial pk, observed_at timestamptz, team_id, player_name, status, note, source)

odds_snapshots(snapshot_id bigserial pk, taken_at timestamptz, window text,  -- morning|pretip|closing|adhoc
               provider text, request_units numeric, raw_ref text)

odds_lines(snapshot_id fk, game_id fk, book text, market text,  -- h2h|spreads|totals
           side text,  -- home|away|over|under
           line numeric null, price_decimal numeric, price_american int,
           provider_last_update timestamptz,
           unique (snapshot_id, game_id, book, market, side))

model_runs(run_id bigserial pk, model_version text, trained_through_date date,
           n_games int, params jsonb, created_at timestamptz)

predictions(pred_id bigserial pk, run_id fk, game_id fk, market text, side text,
            p_model numeric, p_lo numeric, p_hi numeric, features_asof timestamptz, created_at)

bets(bet_id bigserial pk, game_id fk, pred_id fk, agent text, market text, side text,
     line numeric, book text, odds_decimal_at_bet numeric, odds_snapshot_id fk,
     stake numeric, p_model numeric, p_lo numeric, p_hi numeric, ev numeric,
     kelly_fraction numeric, reasoning text, approved_by text, placed_at timestamptz,
     status text,  -- open|won|lost|push|void
     closing_line numeric, closing_price_decimal numeric, closing_snapshot_id fk,
     clv numeric, pnl numeric, graded_at timestamptz)

bankroll_ledger(entry_id bigserial pk, ts timestamptz, kind text,  -- stake|settle|adjust
                bet_id fk null, amount numeric, balance_after numeric)   -- append-only

events(event_id bigserial pk, ts timestamptz default now(), run_id text, agent text,
       department text, action text, state text, target_type text, target_id text,
       message text, payload jsonb, severity text default 'info')

budget_ledger(id bigserial pk, ts timestamptz, provider text, model text, department text,
              priority int, units numeric, tokens_in int, tokens_out int,
              ok boolean, cache_hit boolean, http_status int, latency_ms int)
budget_daily(day date, provider text, model text, department text, calls int, units numeric,
             primary key (day, provider, model, department))   -- atomic upsert
llm_cache(key_hash text pk, provider text, response jsonb, created_at, expires_at)
job_runs(job text, window_key text, started_at, finished_at, status, detail jsonb,
         primary key (job, window_key))
```

Rules baked into the schema
- Closing line = the `closing` snapshot for that game. If it is missing, `clv` stays NULL. It is never filled from another snapshot or from current odds.
- `features_asof` must be <= the snapshot/tip time used. The leakage test checks it for every prediction.
- Pushes: `status='push'`, `pnl=0`, stake returned via ledger `settle`.
- Retention: `events` and `budget_ledger` older than 30 days are rolled into daily summaries (500 MB cap). Odds lines are small (rough estimate: ~2-3k rows/day, order of 100-200 MB/yr; measure in Phase 1, archive to files if needed).

## 7. Event stream for the office UI

One row per thing an agent actually did. The UI renders only these.

```json
{
  "event_id": 48211,
  "ts": "2026-12-20T14:02:11Z",
  "run_id": "2026-12-20-pretip-w2",
  "agent": "skeptic",
  "department": "research",
  "action": "challenge_bet",
  "state": "debating",
  "target": { "type": "game", "id": "0022600412" },
  "message": "Edge relies on a 1-game injury report; asking for 2nd source.",
  "payload": { "bet_candidate_id": 77, "llm_provider": "groq", "degraded": false },
  "severity": "info"
}
```

`state` enum -> bubble -> where the cat goes
| state | Bubble | Location |
|---|---|---|
| working | (none, typing) | own desk |
| waiting_data | ? | own desk |
| debating | chat bubble | meeting table |
| sizing | coin / chart | finance counter |
| recording | (none) | records room |
| idle | music note | break room |
| budget_exhausted | zzz | own desk |
| error | exclamation | own desk |

Rules
- `department` picks the uniform colour. `action` is free text for the activity feed; only `state` drives animation.
- `message` is real output, max 140 chars, no secrets. No synthetic events. If nothing happened, nothing moves.
- Between job runs cats are shown as "off shift" (last event time displayed). A "replay last N hours" mode plays stored events at speed so you can watch; it is labelled REPLAY.
- Delivery: Supabase Realtime subscription on `events` inserts, REST backfill by `event_id > last_seen`, 5 s polling fallback. Browser uses the anon key with RLS: read-only on `events` and public views (`v_bankroll`, `v_open_bets`, `v_budget`, `v_leaderboard`), never on raw LLM payloads.
- Clicking a cat = query `events where agent=? order by event_id desc limit 20` + `bets where agent=?`.

## 8. API budget gateway

One entry point: `gateway.request(kind, task_class, dept, priority, payload, cache_key, ttl)`.

Flow
1. **Cache** (`llm_cache`, odds by `(window, sport)`): hit -> return, log `cache_hit`.
2. **Budget check** against `config/limits.yaml` via atomic `budget_daily` upsert (jobs are stateless and may overlap; state lives in the DB):
   - per provider daily/monthly budget (`reset_rule` per provider: UTC day, rolling 24 h, Pacific midnight, calendar month)
   - per department quota (share of provider budget)
   - **pre-tip reserve**: a configurable slice (default 30%) of each provider's daily budget is held for priority 0/1 calls until the last wave
   - RPM/TPM token bucket per provider/model
3. **Priority queue**: P0 bet-critical (odds snapshots, bettor decisions, head of desk) > P1 pre-tip research > P2 general research > P3 background (postmortems).
4. **Fallback chain** per task class, e.g. summarize: Gemini Flash-Lite -> Cloudflare -> Groq small; judgment: Groq 120B -> Gemini Flash -> OpenRouter `:free` -> Cloudflare.
5. On 429/5xx: mark provider cooling down (honor `retry-after`), move down the chain. Cap retries (OpenRouter counts failures).
6. **Rule-based fallback** when the chain is exhausted: return `degraded=true` with deterministic text (model numbers only). Bettors may still bet on pure model edge; the head of desk logs the degraded mode. Emits `budget_exhausted` -> zzz.
7. Log to `budget_ledger` and emit an event. Provider response headers (Groq `x-ratelimit-*`, Odds API `x-requests-remaining`, Rundown `X-Datapoints`) override local counters.

Config
- `config/limits.yaml`: per provider `{limit, unit, reset_rule, source_url, verified_on}`. CLI `python -m office.tools.limits_check` warns if `verified_on` > 30 days.
- Capacity sanity check: ~12 games x ~7 LLM calls ~ 85 calls/day. Reasoning-tier supply is ~100 (Groq/model) + 20 (Gemini Flash) + 50 (OpenRouter) per day, and Groq's 200k TPD means ~2k tokens per call. So every game gets a compact deterministic dossier (<= ~1.5k tokens). This is a real constraint, not a detail.
- Odds budget example (The Odds API, 3 markets, 1 region = 3 credits/call): 500/mo ~ 16 credits/day ~ 5 calls/day. Morning + closing waves nearly exhausts it. That is why TheRundown is the primary candidate; decide after measuring `X-Datapoints`.

## 9. Modeling baseline (Phase 2 preview, not built now)

Opponent-adjusted team strength: ridge regression on score margin with home-court term, fitted walk-forward (train only on games before the prediction date). Validate before coding: response = final margin (home minus away, points); sign convention fixed; units points; assumption of independent games and constant home advantage; convert margin to win probability and cover probability with a fitted noise scale (sample size reported). Anything fancier only if walk-forward tests show a gain. Tests: no-leakage, calibration, Brier/log loss, CLV. No edge is assumed.

## 10. Repo layout (VS Code)

```
cat-betting-office/
  README.md
  pyproject.toml            # ruff, pytest, deps
  .env.example              # keys listed, no values
  config/
    limits.yaml             # all provider limits + source_url + verified_on
    agents.yaml             # roster, department colours, quotas
    sports/nba.yaml         # odds sport key, markets, schedule URLs
  db/migrations/0001_init.sql ...
  docs/ARCHITECTURE.md  DECISIONS.md  LIMITS_VERIFIED.md
  probe/probe_endpoints.py
  src/office/
    core/        config.py db.py events.py clock.py
    gateway/     budget.py cache.py router.py fallback.py
                 providers/ {odds_*.py llm_*.py stats_*.py}
    sports/      base.py (SportPlugin protocol)  nba/ (schedule, boxscores, injuries)
    agents/      stats/ research/ bettors/ management/ finance/ records/
    model/       strength.py calibration.py kelly.py
    ledger/      bets.py grader.py clv.py
    jobs/        tick.py odds_snapshot.py ingest.py fit.py research_bet.py grade.py audit.py
  tests/         unit/ leakage/ gateway/ ledger/
  web/                       # Vite + TS + Phaser
    src/ office/ panel/ data/ types/
    public/assets/           # original or CC0 art, license noted per file
  .github/workflows/  tick.yml  nightly.yml  probe.yml  ci.yml
```

Secrets: GitHub Actions secrets hold provider keys and the Supabase service key. The browser only gets the Supabase anon key (read-only RLS).

## 11. Gates (unchanged from project brief)
300 graded paper bets, positive average CLV, calibration within tolerance (to be agreed, Q9), zero leakage-test failures. At 3-5 bets/day this is roughly 2-3 months of forward data. Warn when profit is positive but CLV is negative.

## 12. Open questions
See the chat reply; answers get recorded in `docs/DECISIONS.md`.
