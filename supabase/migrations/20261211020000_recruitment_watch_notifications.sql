-- Persistent personal recruitment watch and private in-app notifications.
create table if not exists public.recruitment_watches (
  user_id uuid primary key references auth.users(id) on delete cascade,
  enabled boolean not null default false,
  frequency text not null default 'twice_daily' check (frequency = 'twice_daily'),
  min_fit_score smallint not null default 90 check (min_fit_score between 50 and 100),
  timezone text not null default 'Africa/Kinshasa',
  last_run_at timestamptz,
  last_error text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists recruitment_watches_enabled_idx
  on public.recruitment_watches (enabled, updated_at) where enabled = true;

create table if not exists public.user_notifications (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  notification_type text not null,
  title text not null,
  body text not null,
  data jsonb not null default '{}'::jsonb,
  dedupe_key text not null,
  read_at timestamptz,
  created_at timestamptz not null default now(),
  unique (user_id, dedupe_key)
);
create index if not exists user_notifications_inbox_idx
  on public.user_notifications (user_id, created_at desc);
alter table public.recruitment_watches enable row level security;
alter table public.user_notifications enable row level security;
revoke all on table public.recruitment_watches from anon, authenticated;
revoke all on table public.user_notifications from anon, authenticated;
