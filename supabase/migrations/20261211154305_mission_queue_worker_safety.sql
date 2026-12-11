-- Hardening for the PostgreSQL mission queue consumer.
-- lease_generation is a fencing token: a worker whose lease expired cannot
-- acknowledge or heartbeat a job after another worker has reclaimed it.
alter table public.mission_jobs
  add column if not exists lease_generation bigint not null default 0;

-- Replace the original claim/lease indexes instead of keeping duplicate
-- B-tree indexes that would add write and storage overhead to every queue update.
drop index if exists public.mission_jobs_claim_idx;
create index if not exists mission_jobs_worker_claim_idx
  on public.mission_jobs (priority desc, available_at asc, created_at asc)
  where status = 'queued';

drop index if exists public.mission_jobs_expired_lease_idx;
create index if not exists mission_jobs_worker_expired_lease_idx
  on public.mission_jobs (lease_expires_at, attempt_count)
  where status = 'running';

comment on column public.mission_jobs.lease_generation is
  'Monotonic fencing token incremented on each claim; required for heartbeat/ack.';
comment on table public.mission_jobs is
  'Durable mission queue. Only the trusted backend database role may read or mutate it.';
