-- Phase 1 schema: data, odds, events, budget gateway, job tracking.
-- Timestamps are timestamptz (UTC). Every table carries sport so other sports can plug in later.
-- RLS is enabled on every table with NO policies: only the backend (Postgres role / secret key)
-- can read or write. The UI gets read-only views with policies in Phase 4.

create table if not exists teams (
  team_id text primary key,
  sport   text not null default 'nba',
  abbr    text not null,
  name    text not null
);

create table if not exists games (
  game_id       text primary key,          -- NBA game id, e.g. 0022500001
  sport         text not null default 'nba',
  season        text not null,             -- e.g. 2025-26
  game_date_et  date,
  tipoff_utc    timestamptz,
  home_team_id  text references teams(team_id),
  away_team_id  text references teams(team_id),
  status        text not null default 'scheduled'
                check (status in ('scheduled','live','final','postponed')),
  home_score    int,
  away_score    int,
  updated_at    timestamptz not null default now()
);
create index if not exists games_tipoff_idx on games (tipoff_utc);
create index if not exists games_date_idx   on games (game_date_et);

-- maps a provider's event id (TheRundown, The Odds API, ESPN) to our game_id
create table if not exists game_provider_ids (
  provider          text not null,
  provider_event_id text not null,
  game_id           text not null references games(game_id),
  primary key (provider, provider_event_id)
);

create table if not exists game_team_stats (
  game_id  text not null references games(game_id),
  team_id  text not null references teams(team_id),
  pts      int,
  fga      int,
  fta      int,
  oreb     int,
  tov      int,
  poss_est numeric,                        -- 0.5*[(FGA+0.44*FTA-OREB+TOV) both teams]; computed in code
  source   text not null,
  primary key (game_id, team_id)
);

create table if not exists injuries (
  injury_id   bigserial primary key,
  observed_at timestamptz not null default now(),
  team_id     text references teams(team_id),
  player_name text not null,
  status      text,
  note        text,
  source      text not null
);
create index if not exists injuries_observed_idx on injuries (observed_at);

create table if not exists odds_snapshots (
  snapshot_id      bigserial primary key,
  taken_at         timestamptz not null default now(),
  snapshot_window  text not null check (snapshot_window in ('morning','pretip','closing','adhoc')),
  provider         text not null,
  request_units    numeric,                -- data points / credits the call cost
  provider_delay_s int,                    -- provider's stated data delay (TheRundown free: 300)
  raw_ref          text
);
create index if not exists odds_snapshots_taken_idx on odds_snapshots (taken_at);

create table if not exists odds_lines (
  snapshot_id          bigint not null references odds_snapshots(snapshot_id),
  provider_event_id    text not null,
  game_id              text references games(game_id),   -- null until matched
  book                 text not null,
  market               text not null check (market in ('h2h','spreads','totals')),
  side                 text not null check (side in ('home','away','over','under')),
  line                 numeric,                          -- null for moneyline
  price_american       int not null,
  price_decimal        numeric not null,
  provider_last_update timestamptz,
  unique (snapshot_id, provider_event_id, book, market, side)
);
create index if not exists odds_lines_game_idx on odds_lines (game_id);

create table if not exists events (
  event_id    bigserial primary key,
  ts          timestamptz not null default now(),
  run_id      text,
  agent       text not null,
  department  text not null,
  action      text not null,
  state       text not null,               -- maps to speech-bubble icon in the UI
  target_type text,
  target_id   text,
  message     text,
  payload     jsonb,
  severity    text not null default 'info'
);
create index if not exists events_ts_idx on events (ts);

create table if not exists budget_ledger (
  id          bigserial primary key,
  ts          timestamptz not null default now(),
  provider    text not null,
  model       text,
  department  text,
  priority    int,
  units       numeric,
  tokens_in   int,
  tokens_out  int,
  ok          boolean,
  cache_hit   boolean,
  http_status int,
  latency_ms  int
);
create index if not exists budget_ledger_ts_idx on budget_ledger (ts);

create table if not exists budget_daily (
  day        date not null,
  provider   text not null,
  model      text not null default '',
  department text not null default '',
  calls      int not null default 0,
  units      numeric not null default 0,
  primary key (day, provider, model, department)
);

create table if not exists llm_cache (
  key_hash   text primary key,
  provider   text,
  response   jsonb not null,
  created_at timestamptz not null default now(),
  expires_at timestamptz
);

create table if not exists job_runs (
  job         text not null,
  window_key  text not null,
  started_at  timestamptz not null default now(),
  finished_at timestamptz,
  status      text not null default 'running',
  detail      jsonb,
  primary key (job, window_key)
);

do $$
declare t text;
begin
  foreach t in array array['teams','games','game_provider_ids','game_team_stats','injuries',
    'odds_snapshots','odds_lines','events','budget_ledger','budget_daily','llm_cache','job_runs']
  loop
    execute format('alter table %I enable row level security', t);
  end loop;
end $$;
