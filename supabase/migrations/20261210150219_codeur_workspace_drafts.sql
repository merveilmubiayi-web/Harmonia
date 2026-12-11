-- Brouillons Codeur persistants, cloisonnés par organisation et utilisateur.
create table if not exists public.workspace_code_drafts (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  created_by uuid not null references auth.users(id) on delete cascade,
  provider text not null default 'github' check (provider = 'github'),
  repository_owner text not null,
  repository_name text not null,
  base_branch text not null,
  base_sha text not null,
  objective text not null,
  files jsonb not null default '[]'::jsonb,
  changes jsonb not null default '[]'::jsonb,
  tests jsonb not null default '[]'::jsonb,
  risks jsonb not null default '[]'::jsonb,
  validation_run_id bigint,
  validation_status text not null default 'not_started'
    check (validation_status in ('not_started','queued','in_progress','success','failure','cancelled')),
  validation_summary text,
  committed_sha text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint workspace_code_drafts_files_array check (jsonb_typeof(files) = 'array'),
  constraint workspace_code_drafts_files_count check (jsonb_array_length(files) between 1 and 20)
);
create index if not exists workspace_code_drafts_org_user_idx
  on public.workspace_code_drafts(organization_id, created_by, updated_at desc);
alter table public.workspace_code_drafts enable row level security;
revoke all on public.workspace_code_drafts from anon, authenticated;
-- Accès exclusivement via FastAPI, qui vérifie l'appartenance à l'organisation.
