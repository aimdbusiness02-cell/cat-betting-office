-- Paper bets and the bankroll ledger. Deliberately NOT linked to the games table (which holds NBA.com-derived data
-- that is being retired): a bet carries its own game reference, team names and tip time.
create table if not exists bets (
  bet_id            bigserial primary key,
  placed_at         timestamptz not null,
  sport             text not null default 'nba',
  game_ref          text not null,                 -- 'YYYY-MM-DD|Home Team|Away Team'
  game_date         date not null,
  home_team         text not null,
  away_team         text not null,
  tip_time          timestamptz not null,
  market            text not null check (market in ('moneyline','spread','total')),
  side              text not null check (side in ('home','away','over','under')),
  line              numeric,                       -- spread handicap for the bet side, or the total; null for moneyline
  decimal_odds      numeric not null check (decimal_odds > 1),
  stake             numeric not null check (stake > 0),
  kelly_full        numeric,
  sizing_reason     text,
  p_win             numeric not null,
  p_lose            numeric not null,
  p_lo              numeric,                       -- model uncertainty band on p_win
  p_hi              numeric,
  model_id          text not null,
  agent             text not null,
  reasoning         text,
  odds_source       text,
  odds_snapshot_at  timestamptz,
  status            text not null default 'open' check (status in ('open','graded','void')),
  outcome           text check (outcome in ('win','push','lose')),
  profit            numeric,
  home_score        integer,
  away_score        integer,
  graded_at         timestamptz,
  close_odds_own    numeric,
  close_odds_other  numeric,
  close_line        numeric,
  closing_snapshot_at timestamptz,
  clv               numeric,
  clv_note          text,
  unique nulls not distinct (game_ref, market, side, line, agent)
);
create index if not exists bets_game_idx on bets (game_ref);
create index if not exists bets_placed_idx on bets (placed_at);
alter table bets enable row level security;

create table if not exists bankroll_ledger (
  entry_id  bigserial primary key,
  at        timestamptz not null,
  kind      text not null check (kind in ('start','settle')),
  bet_id    bigint references bets(bet_id),
  amount    numeric not null,
  note      text
);
alter table bankroll_ledger enable row level security;
