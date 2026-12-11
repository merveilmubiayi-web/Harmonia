-- Preserve the user's model choice across durable mission execution and retries.
alter table public.mission_jobs
  add column if not exists model_id text,
  add column if not exists reasoning_effort text
    check (reasoning_effort is null or reasoning_effort in ('low','medium','high','xhigh'));

comment on column public.mission_jobs.model_id is
  'OpenRouter model identifier selected for this mission; null means server automatic routing.';
