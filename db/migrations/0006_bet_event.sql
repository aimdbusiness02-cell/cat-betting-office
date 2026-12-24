-- Link a bet to the odds-provider event it was placed on, so closing prices and final scores can be found.
alter table bets add column if not exists event_id text;
create index if not exists bets_event_idx on bets (event_id);
