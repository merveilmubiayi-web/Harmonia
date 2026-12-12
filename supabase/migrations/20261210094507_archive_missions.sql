-- Keep mission history while allowing users to hide finished missions from active lists.
alter table public.missions
  add column if not exists archived_at timestamptz;

create index if not exists missions_org_unarchived_created_idx
  on public.missions (organization_id, created_at desc)
  where archived_at is null;
