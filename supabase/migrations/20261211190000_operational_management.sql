-- Operational management: mission responsibility, task assignment and blockers.
alter table public.missions
  add column if not exists responsible_user_id uuid references auth.users(id) on delete restrict;

update public.missions
set responsible_user_id = created_by
where responsible_user_id is null;

alter table public.missions
  alter column responsible_user_id set not null;

alter table public.tasks
  add column if not exists assigned_to uuid references auth.users(id) on delete set null,
  add column if not exists blocked_reason text,
  add column if not exists blocked_at timestamptz;

create index if not exists missions_org_responsible_idx
  on public.missions (organization_id, responsible_user_id);

create index if not exists tasks_org_assigned_status_idx
  on public.tasks (organization_id, assigned_to, status);

create index if not exists tasks_org_blocked_idx
  on public.tasks (organization_id, blocked_at)
  where blocked_at is not null;

comment on column public.missions.responsible_user_id is
  'Active organization member accountable for coordinating the mission; existing missions default to their creator.';
comment on column public.tasks.assigned_to is
  'Optional active organization member responsible for following up this task.';
comment on column public.tasks.blocked_reason is
  'Human-entered operational blocker reason; does not overwrite the agent execution status.';
comment on column public.tasks.blocked_at is
  'Timestamp when the operational blocker was raised; null when unblocked.';


-- New missions are initially owned by their creator unless an explicit
-- responsible member is supplied by the management API.
create or replace function public.set_default_mission_responsible()
returns trigger
language plpgsql
set search_path = public, pg_temp
as $$
begin
  new.responsible_user_id := coalesce(new.responsible_user_id, new.created_by);
  return new;
end;
$$;

drop trigger if exists missions_default_responsible_before_insert on public.missions;
create trigger missions_default_responsible_before_insert
before insert on public.missions
for each row execute function public.set_default_mission_responsible();
