-- Keep model preferences on the mission itself, including synchronous runs and manual resumes.
alter table public.missions
  add column if not exists model_id text,
  add column if not exists reasoning_effort text
    check (reasoning_effort is null or reasoning_effort in ('low','medium','high','xhigh'));

comment on column public.missions.model_id is
  'OpenRouter model identifier selected for this mission; null uses the configured default.';
