-- Private, user-owned job opportunities extracted from verified research results.
create table if not exists public.job_opportunities (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  mission_id uuid references public.missions(id) on delete set null,
  title text not null check (char_length(title) between 1 and 300),
  company text,
  location text,
  contract_type text,
  salary text,
  published_at text,
  deadline text,
  description text,
  requirements jsonb not null default '[]'::jsonb,
  source_url text not null check (source_url ~ '^https?://'),
  source_name text,
  fit_score smallint check (fit_score between 0 and 100),
  fit_summary text,
  status text not null default 'saved'
    check (status in ('saved', 'shortlisted', 'applied', 'rejected', 'archived')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (user_id, source_url)
);

create index if not exists job_opportunities_user_status_idx
  on public.job_opportunities (user_id, status, created_at desc);
create index if not exists job_opportunities_mission_idx
  on public.job_opportunities (mission_id) where mission_id is not null;

alter table public.job_opportunities enable row level security;
revoke all on table public.job_opportunities from anon, authenticated;
