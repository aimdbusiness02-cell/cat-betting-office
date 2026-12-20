-- Games where the feed names no home team (neutral venue). Model must apply no home-court advantage.
alter table games add column if not exists neutral_site boolean not null default false;
