-- Desk meetings: every memo is a row, so the office UI (Phase 5) can show the meeting from real activity.
create table if not exists meetings (
  meeting_id  bigserial primary key,
  event_id    text not null references oa_events(event_id),
  snapshot_id bigint references oa_snapshots(snapshot_id) on delete set null,
  sheet_hash  text not null,
  started_at  timestamptz not null default now(),
  finished_at timestamptz,
  outcome     text check (outcome in ('approved','rejected','stand_down','no_view','unavailable')),
  p_market_home numeric,
  delta_home_pp numeric,
  p_final_home  numeric,
  summary     text
);
create index if not exists meetings_event_idx on meetings (event_id, started_at);
alter table meetings enable row level security;

create table if not exists meeting_notes (
  note_id     bigserial primary key,
  meeting_id  bigint not null references meetings(meeting_id) on delete cascade,
  seq         integer not null,
  role        text not null check (role in ('fact_clerk','analyst','skeptic','analyst_rebuttal','head_of_desk')),
  model_key   text,
  provider    text,
  prompt_hash text,
  valid       boolean not null default true,
  problems    jsonb,
  content     jsonb,
  tokens_in   integer,
  tokens_out  integer,
  created_at  timestamptz not null default now(),
  unique (meeting_id, seq)
);
alter table meeting_notes enable row level security;
