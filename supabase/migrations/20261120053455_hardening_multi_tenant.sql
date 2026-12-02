-- AI TEAM — migration 2 : durcissement multi-tenant
-- Prérequis : 20261120053437_initial_schema.sql appliquée.
-- À appliquer une seule fois. Tester d'abord sur un projet de staging.

-- 1. Droits minimaux.
--    Supabase accorde par défaut ALL aux rôles anon et authenticated sur les tables de public.
--    On repart de zéro, puis on n'accorde que ce que le client doit lire ou modifier directement.
revoke all on all tables in schema public from anon, authenticated;
alter default privileges in schema public revoke all on tables from anon, authenticated;

grant select, insert, update on public.profiles to authenticated;
grant select, update on public.organizations to authenticated;
grant select on public.memberships to authenticated;
grant select, insert, update on public.conversations to authenticated;
grant select on public.messages to authenticated;
grant select on public.missions to authenticated;
grant select on public.tasks to authenticated;
grant select on public.approvals to authenticated;
grant select on public.audit_logs to authenticated;

-- 2. Les écritures métier passent par le backend FastAPI (authentifié, contrôle des rôles, audit).
--    Le navigateur ne crée plus d'organisation, de mission ni de message directement.
drop policy if exists "organization_insert_creator" on public.organizations;
drop policy if exists "mission_insert_org_member" on public.missions;
drop policy if exists "message_insert_org_member" on public.messages;

-- 3. Cohérence d'organisation imposée par la base : une ligne enfant ne peut pas
--    pointer vers un parent appartenant à une autre organisation.
alter table public.conversations add constraint conversations_id_org_key unique (id, organization_id);
alter table public.missions add constraint missions_id_org_key unique (id, organization_id);
alter table public.tasks add constraint tasks_id_org_key unique (id, organization_id);

alter table public.messages add constraint messages_conversation_org_fkey
  foreign key (conversation_id, organization_id)
  references public.conversations (id, organization_id) on delete cascade;

alter table public.missions add constraint missions_conversation_org_fkey
  foreign key (conversation_id, organization_id)
  references public.conversations (id, organization_id) on delete set null (conversation_id);

alter table public.tasks add constraint tasks_mission_org_fkey
  foreign key (mission_id, organization_id)
  references public.missions (id, organization_id) on delete cascade;

alter table public.approvals add constraint approvals_task_org_fkey
  foreign key (task_id, organization_id)
  references public.tasks (id, organization_id) on delete cascade;

-- 4. Ordre fiable : now() est identique pour toutes les lignes d'une même transaction.
alter table public.conversations alter column created_at set default clock_timestamp();
alter table public.missions alter column created_at set default clock_timestamp();
alter table public.tasks alter column created_at set default clock_timestamp();
alter table public.messages alter column created_at set default clock_timestamp();
alter table public.approvals alter column created_at set default clock_timestamp();
alter table public.audit_logs alter column created_at set default clock_timestamp();

alter table public.tasks add column if not exists position integer not null default 0;
create index if not exists tasks_mission_position_idx on public.tasks (mission_id, position);

-- 5. Une seule demande d'approbation en attente par tâche.
create unique index if not exists approvals_one_pending_per_task_idx
  on public.approvals (task_id) where status = 'pending';

-- 6. Index sur les clés étrangères utilisées par les requêtes.
create index if not exists missions_conversation_idx on public.missions (conversation_id);
create index if not exists tasks_organization_idx on public.tasks (organization_id);
create index if not exists approvals_task_idx on public.approvals (task_id);

-- 7. updated_at tenu à jour par la base.
create or replace function public.set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at := clock_timestamp();
  return new;
end;
$$;

create trigger profiles_set_updated_at before update on public.profiles
  for each row execute function public.set_updated_at();
create trigger conversations_set_updated_at before update on public.conversations
  for each row execute function public.set_updated_at();
create trigger missions_set_updated_at before update on public.missions
  for each row execute function public.set_updated_at();
create trigger tasks_set_updated_at before update on public.tasks
  for each row execute function public.set_updated_at();

-- 8. Une organisation garde toujours au moins un propriétaire actif.
create or replace function public.keep_one_active_owner()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if old.role = 'owner' and old.status = 'active'
     and (new.role <> 'owner' or new.status <> 'active')
     and not exists (
       select 1 from public.memberships m
       where m.organization_id = old.organization_id
         and m.id <> old.id
         and m.role = 'owner'
         and m.status = 'active'
     ) then
    raise exception 'Une organisation doit conserver au moins un propriétaire actif'
      using errcode = 'check_violation';
  end if;
  return new;
end;
$$;

create trigger memberships_keep_one_active_owner before update on public.memberships
  for each row execute function public.keep_one_active_owner();
