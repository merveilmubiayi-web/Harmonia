-- AI TEAM / HARMONIA — table des connecteurs (intégrations) d'une organisation.
-- Cadre uniquement : statut et référence de secret, aucune exécution réelle de connecteur.
create table public.integrations (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  provider text not null check (char_length(provider) between 1 and 60),
  status text not null default 'not_configured'
    check (status in ('not_configured', 'connected', 'error', 'disconnected')),
  -- Référence vers un secret stocké ailleurs (nom de variable d'environnement, chemin de
  -- coffre...) — jamais la valeur du secret elle-même.
  secret_reference text check (secret_reference is null or char_length(secret_reference) <= 200),
  created_by uuid not null references auth.users(id) on delete restrict,
  created_at timestamptz not null default clock_timestamp(),
  updated_at timestamptz not null default clock_timestamp(),
  unique (organization_id, provider)
);

alter table public.integrations enable row level security;

create policy "integration_select_member" on public.integrations
for select to authenticated using (public.is_active_org_member(organization_id));

-- Lecture seule pour authenticated : toute écriture passe par l'API serveur (capacités
-- INTEGRATIONS_MANAGE), jamais directement via PostgREST — ces lignes référencent des
-- secrets, pas seulement des préférences d'affichage.
grant select on public.integrations to authenticated;

create trigger integrations_set_updated_at before update on public.integrations
  for each row execute function public.set_updated_at();

create index integrations_organization_idx on public.integrations (organization_id);
