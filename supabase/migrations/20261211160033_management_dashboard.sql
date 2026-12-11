-- Management dashboard foundations: task priority and optional due date.
alter table public.tasks
  add column if not exists priority text not null default 'normal'
    check (priority in ('low', 'normal', 'high', 'urgent')),
  add column if not exists due_at timestamptz;

create index if not exists tasks_org_due_idx
  on public.tasks (organization_id, due_at)
  where due_at is not null;

create index if not exists tasks_org_status_updated_idx
  on public.tasks (organization_id, status, updated_at desc);

comment on column public.tasks.priority is
  'Management priority: low, normal, high, urgent. Existing tasks default to normal.';
comment on column public.tasks.due_at is
  'Optional task deadline; null means no deadline has been assigned.';
