-- Quarantine the retired data layer (decision 24/25). Nothing is deleted. The tables move to a schema that nothing
-- reads: NBA.com-derived games and stats, TheRundown odds/events, and the unverified ESPN injury feed.
-- The schema is not exposed to the browser API (only `public` is), and active code never names these tables.
create schema if not exists quarantine;
comment on schema quarantine is 'Retired data: NBA.com-derived, TheRundown-derived and ESPN-derived rows. Not used by any code. Terms conflicts, see docs/COMPLIANCE.md.';
alter table if exists public.game_team_stats  set schema quarantine;
alter table if exists public.game_provider_ids set schema quarantine;
alter table if exists public.odds_lines       set schema quarantine;
alter table if exists public.odds_snapshots   set schema quarantine;
alter table if exists public.provider_events  set schema quarantine;
alter table if exists public.injuries         set schema quarantine;
alter table if exists public.games            set schema quarantine;
