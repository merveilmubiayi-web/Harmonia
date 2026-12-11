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
security definer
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

-- Defense in depth: the application validates assignments, and PostgreSQL also
-- rejects any responsible/assigned user who is not an active member of the same
-- organization (including writes from future backend paths).
create or replace function public.require_active_org_member(
  target_organization_id uuid,
  target_user_id uuid,
  field_label text
)
returns void
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  if target_user_id is not null and not exists (
    select 1
    from public.memberships
    where organization_id = target_organization_id
      and user_id = target_user_id
      and status = 'active'
  ) then
    raise exception '% doit appartenir à l''organisation et être actif.', field_label
      using errcode = '23514';
  end if;
end;
$$;

create or replace function public.validate_mission_responsible_member()
returns trigger
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  perform public.require_active_org_member(
    new.organization_id, new.responsible_user_id, 'Le responsable de mission'
  );
  return new;
end;
$$;

drop trigger if exists missions_validate_responsible_before_write on public.missions;
create trigger missions_validate_responsible_before_write
before insert or update of organization_id, responsible_user_id on public.missions
for each row execute function public.validate_mission_responsible_member();

create or replace function public.validate_task_assignee_member()
returns trigger
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  perform public.require_active_org_member(
    new.organization_id, new.assigned_to, 'Le responsable de tâche'
  );
  return new;
end;
$$;

drop trigger if exists tasks_validate_assignee_before_write on public.tasks;
create trigger tasks_validate_assignee_before_write
before insert or update of organization_id, assigned_to on public.tasks
for each row execute function public.validate_task_assignee_member();
revoke all on function public.require_active_org_member(uuid, uuid, text) from public, anon, authenticated;
revoke all on function public.validate_mission_responsible_member() from public, anon, authenticated;
revoke all on function public.validate_task_assignee_member() from public, anon, authenticated;

