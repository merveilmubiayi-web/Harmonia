-- Durable idempotency ledger for approved external connector actions.
-- A row is reserved before contacting a provider. An abandoned 'executing' row
-- is deliberately not retried automatically because the provider may have acted.
create table if not exists public.connector_action_executions (
  approval_id uuid primary key references public.approvals(id) on delete cascade,
  action_fingerprint char(64) not null,
  status text not null default 'executing'
    check (status in ('executing', 'succeeded', 'failed', 'unknown')),
  result jsonb,
  error text,
  created_at timestamptz not null default clock_timestamp(),
  updated_at timestamptz not null default clock_timestamp(),
  finished_at timestamptz
);

create index if not exists connector_action_executions_status_idx
  on public.connector_action_executions (status, updated_at);

alter table public.connector_action_executions enable row level security;
revoke all on table public.connector_action_executions from anon, authenticated;

comment on table public.connector_action_executions is
  'One-shot ledger for approved external actions. Executing/unknown entries are never replayed automatically.';
