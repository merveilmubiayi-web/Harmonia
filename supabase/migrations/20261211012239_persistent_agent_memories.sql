-- Persistent, tenant-aware memory for Harmonia.
-- User memories follow the person across conversations and organizations.
-- Organization memories are shared only with active members of that organization.
create table if not exists public.agent_memories (
  id uuid primary key default gen_random_uuid(),
  scope text not null check (scope in ('user', 'organization')),
  user_id uuid references auth.users(id) on delete cascade,
  organization_id uuid references public.organizations(id) on delete cascade,
  created_by uuid not null references auth.users(id) on delete restrict,
  category text not null check (category in ('preference','professional','project','decision','goal','workflow','identity')),
  content text not null check (char_length(content) between 3 and 2000),
  confidence numeric(3,2) not null default 0.80 check (confidence >= 0 and confidence <= 1),
  source_conversation_id uuid references public.conversations(id) on delete set null,
  source_mission_id uuid references public.missions(id) on delete set null,
  status text not null default 'active' check (status in ('active','archived')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint agent_memories_scope_owner_check check (
    (scope = 'user' and user_id is not null and organization_id is null)
    or (scope = 'organization' and organization_id is not null)
  )
);

create index if not exists agent_memories_user_active_idx
  on public.agent_memories(user_id, updated_at desc) where scope='user' and status='active';
create index if not exists agent_memories_org_active_idx
  on public.agent_memories(organization_id, updated_at desc) where scope='organization' and status='active';

alter table public.agent_memories enable row level security;
drop policy if exists agent_memories_read_owner_or_member on public.agent_memories;
create policy agent_memories_read_owner_or_member
  on public.agent_memories for select to authenticated
  using (
    (scope='user' and user_id=(select auth.uid()))
    or (scope='organization' and public.is_active_org_member(organization_id))
  );
revoke all on public.agent_memories from anon, authenticated;
-- No direct Data API grant: memory access goes through authenticated FastAPI routes only.

drop trigger if exists agent_memories_set_updated_at on public.agent_memories;
create trigger agent_memories_set_updated_at
  before update on public.agent_memories
  for each row execute function public.set_updated_at();
