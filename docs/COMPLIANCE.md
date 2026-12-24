# CB Office: Compliance and data-source register

Not legal advice. This file records what we verified, from where, and the rules we follow. Re-check each source before relying on it; terms change.

## Standing rules
1. Paper betting only. No real money, no Telegram, no public bet feed until: the four gates pass (see project rules) AND the owner has checked the law for their jurisdiction AND each platform's rules on gambling content.
2. Every data source must have its terms read and recorded in the register below BEFORE its data is stored.
3. Raw provider data is never committed to git (the repo is public). `data/` is git-ignored.
4. No raw provider data is shown to end users unless the source's terms allow display.
5. No NBA or team names/logos in the project name, branding or UI art. Team names appear only as plain factual text, if at all, in private views. Cat characters and art are original.
6. Retention limits in the register are enforced by a purge job, not by memory.
7. Secrets only in `.env` (git-ignored) and GitHub Actions secrets.

## Source register (verified 2026-12-23 unless noted)
| Source | Terms read | Allowed for us | Status |
|---|---|---|---|
| NBA.com / stats.nba.com / cdn.nba.com | NBA.com Terms of Use, section 9 (NBA Statistics) | NOT allowed: stats barred in connection with gambling, and for any regularly updated comprehensive stats database without consent | REMOVE. Stop collecting; replace; purge after replacement works |
| TheRundown (free plan) | docs.therundown.io licensing-and-attribution | Internal/personal use only; no display to end users; store at most 24 h; history needs a paid tier | Use only as a 24 h cache; purge older rows |
| The Odds API | the-odds-api.com terms (updated 2026-08-31) | Storing and retaining data, display, research allowed; reselling a raw feed is not | Candidate for odds history. Free plan 500 credits/month (verify again) |
| Mendeley "Bet Better" NBA dataset | CC BY 4.0 | Allowed with credit (Edward Glush / Bet Better) | Candidate for historical results and closing probabilities. Not yet downloaded or inspected |
| ESPN injury JSON | Not verified (unofficial endpoint) | Unknown | Treat as NOT allowed until a source with verified terms replaces it |
| Statyx, DunkAPI | Not verified | Unknown | Evaluate in Phase 3 |

## Open items
- Replace NBA.com-derived tables (games, game_team_stats) with an allowed source, then purge.
- Add a purge job for TheRundown rows older than 24 h.
- Verify The Odds API free-tier limits and the scores/events endpoints from their own pages.
- Owner: check the law for betting-related software and any future real-money or public posting in your country before Phase 6 or 7.
- Credit the Mendeley dataset in the repo README if it is used.
