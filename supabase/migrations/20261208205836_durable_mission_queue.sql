-- Durable PostgreSQL-backed queue for mission execution.
-- The API enqueues work; an independent worker claims jobs with SKIP LOCKED.
-- No client role receives direct access. The trusted backend DB role bypasses RLS.

create table if not exists public.mission_jobs (
  id uuid primary key default gen_random_uuid(),
  mission_id uuid not null unique references public.missions(id) on delete cascade,
  organization_id uuid not null references public.organizations(id) on delete cascade,
  created_by uuid not null references auth.users(id) on delete restrict,
  status text not null default 'queued'
    check (status in ('queued', 'running', 'completed', 'failed', 'cancelled')),
  priority smallint not null default 0,
  attempt_count integer not null default 0 check (attempt_count >= 0),
  max_attempts integer not null default 5 check (max_attempts between 1 and 20),
  available_at timestamptz not null default now(),
  locked_by text,
  locked_at timestamptz,
  lease_expires_at timestamptz,
  last_heartbeat_at timestamptz,
  last_error text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  started_at timestamptz,
  finished_at timestamptz,
  constraint mission_jobs_lock_state_check check (
    (status = 'running' and locked_by is not null and lease_expires_at is not null)
    or
    (status <> 'running' and locked_by is null and lease_expires_at is null)
  )
);

create index if not exists mission_jobs_claim_idx
  on public.mission_jobs (priority desc, available_at asc, created_at asc)
  where status = 'queued';

create index if not exists mission_jobs_expired_lease_idx
  on public.mission_jobs (lease_expires_at)
  where status = 'running';

create index if not exists mission_jobs_org_created_idx
  on public.mission_jobs (organization_id, created_at desc);

alter table public.mission_jobs enable row level security;

-- Queue internals are never exposed through the Supabase Data API.
revoke all on table public.mission_jobs from anon, authenticated;
