create table if not exists public.claude_codeur_runs (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  created_by uuid not null references auth.users(id) on delete cascade,
  repository_owner text not null,
  repository_name text not null,
  base_branch text not null,
  base_sha text not null,
  work_branch text not null,
  objective text not null,
  nonce_hash text not null,
  status text not null default 'queued'
    check (status in ('queued', 'running', 'success', 'failure', 'cancelled')),
  github_run_id bigint,
  pull_request_url text,
  summary text,
  files_changed jsonb not null default '[]'::jsonb,
  tests_run jsonb not null default '[]'::jsonb,
  blockers jsonb not null default '[]'::jsonb,
  next_steps jsonb not null default '[]'::jsonb,
  report jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  expires_at timestamptz not null default (now() + interval '2 hours'),
  constraint claude_codeur_runs_files_array check (jsonb_typeof(files_changed) = 'array'),
  constraint claude_codeur_runs_tests_array check (jsonb_typeof(tests_run) = 'array'),
  constraint claude_codeur_runs_blockers_array check (jsonb_typeof(blockers) = 'array'),
  constraint claude_codeur_runs_next_steps_array check (jsonb_typeof(next_steps) = 'array')
);

create index if not exists claude_codeur_runs_org_creator_updated_idx
  on public.claude_codeur_runs (organization_id, created_by, updated_at desc);

create index if not exists claude_codeur_runs_expiry_idx
  on public.claude_codeur_runs (expires_at)
  where status in ('queued', 'running');

alter table public.claude_codeur_runs enable row level security;
revoke all on public.claude_codeur_runs from anon, authenticated;
