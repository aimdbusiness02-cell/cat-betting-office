-- HoopsAPI data (free plan; terms read 2026-12-26: no rule on storage, resale/redistribution of raw odds banned,
-- so this stays private: never committed, never shown publicly as raw prices).
create table if not exists hp_games (
  game_id       text primary key,
  start_time    timestamptz not null,
  home_team     text not null,
  away_team     text not null,
  first_seen_at timestamptz not null default now(),
  last_seen_at  timestamptz not null default now()
);
create index if not exists hp_games_start_idx on hp_games (start_time);
alter table hp_games enable row level security;

create table if not exists hp_snapshots (
  snapshot_id bigserial primary key,
  fetched_at  timestamptz not null,
  kind        text not null check (kind in ('morning','closing','adhoc')),
  n_games     integer not null,
  n_lines     integer not null
);
alter table hp_snapshots enable row level security;

create table if not exists hp_lines (
  snapshot_id   bigint not null references hp_snapshots(snapshot_id) on delete cascade,
  game_id       text not null references hp_games(game_id),
  bookmaker     text not null,
  market        text not null check (market in ('moneyline','spread','total')),
  side          text not null check (side in ('home','away','over','under')),
  point         numeric,
  price_decimal numeric not null check (price_decimal > 1),
  captured_at   timestamptz,
  primary key (snapshot_id, game_id, bookmaker, market, side)
);
create index if not exists hp_lines_game_idx on hp_lines (game_id);
alter table hp_lines enable row level security;
