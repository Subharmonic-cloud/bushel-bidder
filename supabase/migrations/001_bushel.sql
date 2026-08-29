-- Supabase: store farm + bids + scrape status (replaces JSON files on Vercel)
create table if not exists farm (
  id text primary key default 'singleton',
  name text not null,
  acres numeric not null,
  yield_per_acre numeric not null,
  storage numeric not null,
  cost numeric not null
);
create table if not exists bids (
  buyer_id text primary key,
  bid numeric not null,
  updated timestamptz not null,
  source text not null
);
create table if not exists scrape_status (
  buyer_id text primary key,
  last_attempt timestamptz not null,
  ok boolean not null,
  error text
);
