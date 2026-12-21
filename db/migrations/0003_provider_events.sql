-- One row per odds-provider event; linked to our games row once the schedule is known.
create table if not exists provider_events (
  provider          text not null,
  provider_event_id text not null,
  event_date_utc    timestamptz,
  status            text,
  home_team_id      text references teams(team_id),   -- null if the team name could not be matched
  away_team_id      text references teams(team_id),
  home_name         text,
  away_name         text,
  game_id           text references games(game_id),
  first_seen_at     timestamptz not null default now(),
  last_seen_at      timestamptz not null default now(),
  primary key (provider, provider_event_id)
);
alter table provider_events enable row level security;
