-- AI TEAM — initial multi-tenant schema
-- Apply through Supabase SQL Editor or Supabase CLI.
-- Review this migration in a staging project before production.

create extension if not exists pgcrypto;

create type public.member_role as enum ('owner', 'admin', 'member', 'approver');
create type public.mission_status as enum ('queued', 'running', 'waiting_approval', 'completed', 'failed', 'cancelled');
create type public.task_status as enum ('queued', 'running', 'waiting_approval', 'completed', 'failed', 'cancelled');
create type public.approval_status as enum ('pending', 'approved', 'rejected', 'expired');

create table public.organizations (
  id uuid primary key default gen_random_uuid(),
  name text not null check (char_length(name) between 1 and 160),
  created_by uuid not null references auth.users(id) on delete restrict,
  created_at timestamptz not null default now()
);

create table public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  display_name text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table public.memberships (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  role public.member_role not null default 'member',
  status text not null default 'active' check (status in ('active', 'invited', 'suspended')),
  created_at timestamptz not null default now(),
  unique (organization_id, user_id)
);

create table public.conversations (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  created_by uuid not null references auth.users(id) on delete restrict,
  title text not null default 'Nouvelle conversation',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table public.messages (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  conversation_id uuid not null references public.conversations(id) on delete cascade,
  role text not null check (role in ('user', 'assistant', 'agent', 'system')),
  agent_key text,
  content text not null,
  created_at timestamptz not null default now()
);

create table public.missions (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  conversation_id uuid references public.conversations(id) on delete set null,
  created_by uuid not null references auth.users(id) on delete restrict,
  title text not null,
  objective text not null,
  status public.mission_status not null default 'queued',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table public.tasks (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  mission_id uuid not null references public.missions(id) on delete cascade,
  agent_key text not null,
  title text not null,
  input jsonb not null default '{}'::jsonb,
  output jsonb,
  status public.task_status not null default 'queued',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table public.approvals (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  task_id uuid not null references public.tasks(id) on delete cascade,
  requested_by uuid not null references auth.users(id) on delete restrict,
  decided_by uuid references auth.users(id) on delete restrict,
  status public.approval_status not null default 'pending',
  action_summary text not null,
  decision_note text,
  created_at timestamptz not null default now(),
  decided_at timestamptz
);

create table public.audit_logs (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  actor_id uuid references auth.users(id) on delete set null,
  event_type text not null,
  payload jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create index memberships_user_org_idx on public.memberships(user_id, organization_id);
create index conversations_org_updated_idx on public.conversations(organization_id, updated_at desc);
create index messages_conversation_created_idx on public.messages(conversation_id, created_at);
create index missions_org_created_idx on public.missions(organization_id, created_at desc);
create index tasks_mission_idx on public.tasks(mission_id, created_at);
create index approvals_org_status_idx on public.approvals(organization_id, status);
create index audit_logs_org_created_idx on public.audit_logs(organization_id, created_at desc);

-- Helper functions: membership checks run with a fixed search_path.
create or replace function public.is_active_org_member(target_org uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.memberships m
    where m.organization_id = target_org
      and m.user_id = (select auth.uid())
      and m.status = 'active'
  );
$$;

create or replace function public.has_org_role(target_org uuid, allowed_roles public.member_role[])
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.memberships m
    where m.organization_id = target_org
      and m.user_id = (select auth.uid())
      and m.status = 'active'
      and m.role = any(allowed_roles)
  );
$$;

revoke all on function public.is_active_org_member(uuid) from public;
revoke all on function public.has_org_role(uuid, public.member_role[]) from public;
grant execute on function public.is_active_org_member(uuid) to authenticated;
grant execute on function public.has_org_role(uuid, public.member_role[]) to authenticated;

alter table public.profiles enable row level security;
alter table public.organizations enable row level security;
alter table public.memberships enable row level security;
alter table public.conversations enable row level security;
alter table public.messages enable row level security;
alter table public.missions enable row level security;
alter table public.tasks enable row level security;
alter table public.approvals enable row level security;
alter table public.audit_logs enable row level security;

create policy "profile_select_self" on public.profiles
for select to authenticated using (id = (select auth.uid()));
create policy "profile_insert_self" on public.profiles
for insert to authenticated with check (id = (select auth.uid()));
create policy "profile_update_self" on public.profiles
for update to authenticated using (id = (select auth.uid())) with check (id = (select auth.uid()));

create policy "organization_select_member" on public.organizations
for select to authenticated using (public.is_active_org_member(id));
create policy "organization_insert_creator" on public.organizations
for insert to authenticated with check (created_by = (select auth.uid()));
create policy "organization_update_admin" on public.organizations
for update to authenticated
using (public.has_org_role(id, array['owner','admin']::public.member_role[]))
with check (public.has_org_role(id, array['owner','admin']::public.member_role[]));

create policy "membership_select_org_member" on public.memberships
for select to authenticated using (public.is_active_org_member(organization_id));
-- Membership writes intentionally have no client-side policies in the MVP.
-- Add invitation/role-management RPCs with server-side authorization before enabling them.

create policy "conversation_select_org_member" on public.conversations
for select to authenticated using (public.is_active_org_member(organization_id));
create policy "conversation_insert_org_member" on public.conversations
for insert to authenticated with check (
  created_by = (select auth.uid()) and public.is_active_org_member(organization_id)
);
create policy "conversation_update_org_admin_or_creator" on public.conversations
for update to authenticated
using (
  public.is_active_org_member(organization_id)
  and (created_by = (select auth.uid()) or public.has_org_role(organization_id, array['owner','admin']::public.member_role[]))
)
with check (public.is_active_org_member(organization_id));

create policy "message_select_org_member" on public.messages
for select to authenticated using (
  public.is_active_org_member(organization_id)
  and exists (
    select 1 from public.conversations c
    where c.id = conversation_id and c.organization_id = messages.organization_id
  )
);
create policy "message_insert_org_member" on public.messages
for insert to authenticated with check (
  public.is_active_org_member(organization_id)
  and role = 'user'
  and exists (
    select 1 from public.conversations c
    where c.id = conversation_id and c.organization_id = messages.organization_id
  )
);
-- Assistant/agent message writes should be performed by a trusted backend after JWT verification.

create policy "mission_select_org_member" on public.missions
for select to authenticated using (public.is_active_org_member(organization_id));
create policy "mission_insert_org_member" on public.missions
for insert to authenticated with check (
  created_by = (select auth.uid()) and public.is_active_org_member(organization_id)
);
-- Mission status transitions are reserved for trusted backend logic.

create policy "task_select_org_member" on public.tasks
for select to authenticated using (public.is_active_org_member(organization_id));
-- Task writes are reserved for trusted backend logic.

create policy "approval_select_org_member" on public.approvals
for select to authenticated using (public.is_active_org_member(organization_id));
-- Approval decisions must go through a backend endpoint that checks approver role,
-- pending status, organization, and allowed state transition.

create policy "audit_select_admin" on public.audit_logs
for select to authenticated
using (public.has_org_role(organization_id, array['owner','admin']::public.member_role[]));
-- Audit log inserts are reserved for trusted backend logic.

grant select, insert, update on public.profiles to authenticated;
grant select, insert, update on public.organizations to authenticated;
grant select on public.memberships to authenticated;
grant select, insert, update on public.conversations to authenticated;
grant select, insert on public.messages to authenticated;
grant select, insert on public.missions to authenticated;
grant select on public.tasks to authenticated;
grant select on public.approvals to authenticated;
grant select on public.audit_logs to authenticated;
