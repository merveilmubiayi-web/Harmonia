alter table public.claude_codeur_runs
  add column if not exists mission_id uuid references public.missions(id) on delete cascade,
  add column if not exists task_id uuid references public.tasks(id) on delete cascade;

alter table public.claude_codeur_runs
  add constraint claude_codeur_mission_task_pair
  check ((mission_id is null) = (task_id is null));

create unique index if not exists claude_codeur_runs_task_unique
  on public.claude_codeur_runs(task_id)
  where task_id is not null;
