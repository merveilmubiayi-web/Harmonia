-- Phase 1: personal and professional intelligence profiles.
-- Personal data remains user-owned and is never attached to an organization by default.

alter table public.profiles
  add column if not exists phone text,
  add column if not exists location text,
  add column if not exists timezone text not null default 'Africa/Kinshasa',
  add column if not exists preferred_language text not null default 'fr';

create table if not exists public.professional_profiles (
  user_id uuid primary key references auth.users(id) on delete cascade,
  headline text,
  summary text,
  "current_role" text,
  company_name text,
  industry text,
  skills text[] not null default '{}',
  experience jsonb not null default '[]'::jsonb,
  education jsonb not null default '[]'::jsonb,
  job_preferences jsonb not null default '{}'::jsonb,
  availability jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint professional_profiles_headline_length check (headline is null or char_length(headline) <= 180),
  constraint professional_profiles_summary_length check (summary is null or char_length(summary) <= 5000),
  constraint professional_profiles_current_role_length check (current_role is null or char_length("current_role") <= 160),
  constraint professional_profiles_company_length check (company_name is null or char_length(company_name) <= 160),
  constraint professional_profiles_industry_length check (industry is null or char_length(industry) <= 120),
  constraint professional_profiles_skills_count check (cardinality(skills) <= 80),
  constraint professional_profiles_experience_array check (jsonb_typeof(experience) = 'array'),
  constraint professional_profiles_education_array check (jsonb_typeof(education) = 'array'),
  constraint professional_profiles_job_preferences_object check (jsonb_typeof(job_preferences) = 'object'),
  constraint professional_profiles_availability_object check (jsonb_typeof(availability) = 'object')
);

create index if not exists professional_profiles_updated_idx
  on public.professional_profiles(updated_at desc);

alter table public.professional_profiles enable row level security;

drop policy if exists professional_profile_select_self on public.professional_profiles;
create policy professional_profile_select_self
  on public.professional_profiles for select to authenticated
  using (user_id = (select auth.uid()));

drop policy if exists professional_profile_insert_self on public.professional_profiles;
create policy professional_profile_insert_self
  on public.professional_profiles for insert to authenticated
  with check (user_id = (select auth.uid()));

drop policy if exists professional_profile_update_self on public.professional_profiles;
create policy professional_profile_update_self
  on public.professional_profiles for update to authenticated
  using (user_id = (select auth.uid()))
  with check (user_id = (select auth.uid()));

grant select, insert, update on public.professional_profiles to authenticated;

drop trigger if exists professional_profiles_set_updated_at on public.professional_profiles;
create trigger professional_profiles_set_updated_at
  before update on public.professional_profiles
  for each row execute function public.set_updated_at();
