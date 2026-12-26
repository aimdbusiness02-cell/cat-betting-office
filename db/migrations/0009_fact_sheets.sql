-- One fact sheet per game per odds snapshot: plain-code summary the research agents read (Phase 3). Derived from
-- private price data, so it stays private (RLS on, no policies).
create table if not exists fact_sheets (
  sheet_id    bigserial primary key,
  event_id    text not null references oa_events(event_id),
  snapshot_id bigint not null references oa_snapshots(snapshot_id) on delete cascade,
  kind        text not null check (kind in ('morning','closing','adhoc')),
  built_at    timestamptz not null default now(),
  flag        text not null check (flag in ('none','small','big','unknown')),
  sheet       jsonb not null,
  sheet_hash  text not null,
  unique (event_id, snapshot_id)
);
create index if not exists fact_sheets_event_idx on fact_sheets (event_id, built_at);
alter table fact_sheets enable row level security;
