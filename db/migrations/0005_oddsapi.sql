-- The Odds API data (terms: storage and retention allowed, display allowed, no resale of the raw feed).
-- Separate from the older provider tables on purpose, and not linked to the games table.
create table if not exists oa_events (
  event_id        text primary key,
  commence_time   timestamptz not null,
  home_team       text not null,
  away_team       text not null,
  completed       boolean not null default false,
  home_score      integer,
  away_score      integer,
  scores_fetched_at timestamptz,
  first_seen_at   timestamptz not null default now(),
  last_seen_at    timestamptz not null default now()
);
create index if not exists oa_events_commence_idx on oa_events (commence_time);
alter table oa_events enable row level security;

create table if not exists oa_snapshots (
  snapshot_id       bigserial primary key,
  fetched_at        timestamptz not null,
  kind              text not null check (kind in ('morning','closing','adhoc')),
  markets           text not null,
  credits_cost      numeric,
  credits_remaining numeric,
  n_events          integer not null,
  n_lines           integer not null
);
alter table oa_snapshots enable row level security;

create table if not exists oa_lines (
  snapshot_id      bigint not null references oa_snapshots(snapshot_id) on delete cascade,
  event_id         text not null references oa_events(event_id),
  bookmaker        text not null,
  market           text not null check (market in ('moneyline','spread','total')),
  side             text not null check (side in ('home','away','over','under')),
  point            numeric,
  price_decimal    numeric not null check (price_decimal > 1),
  book_last_update timestamptz,
  primary key (snapshot_id, event_id, bookmaker, market, side)
);
create index if not exists oa_lines_event_idx on oa_lines (event_id);
alter table oa_lines enable row level security;
