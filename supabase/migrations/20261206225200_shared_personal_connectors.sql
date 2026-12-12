-- Connecteurs Harmonia : connexions partagees par organisation ou privees par membre.
-- Les identifiants OAuth sont isoles dans connector_credentials, inaccessible au role API public.
create table public.connector_connections (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  provider text not null check (provider in ('google_drive','gmail','google_calendar','microsoft_365','slack','notion','hubspot','github')),
  scope text not null check (scope in ('organization','personal')),
  owner_user_id uuid references auth.users(id) on delete cascade,
  status text not null default 'pending' check (status in ('pending','connected','error','revoked','expired')),
  account_label text,
  granted_scopes text[] not null default '{}',
  connected_by uuid not null references auth.users(id) on delete restrict,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  revoked_at timestamptz,
  constraint connector_scope_owner_check check (
    (scope = 'organization' and owner_user_id is null) or
    (scope = 'personal' and owner_user_id is not null)
  )
);
create unique index connector_org_provider_unique
  on public.connector_connections(organization_id, provider) where scope = 'organization' and status <> 'revoked';
create unique index connector_personal_provider_unique
  on public.connector_connections(organization_id, owner_user_id, provider)
  where scope = 'personal' and status <> 'revoked';
create index connector_connections_org_idx on public.connector_connections(organization_id, scope, status);
create index connector_connections_owner_idx on public.connector_connections(owner_user_id) where owner_user_id is not null;

create table public.connector_credentials (
  connection_id uuid primary key references public.connector_connections(id) on delete cascade,
  access_token_ciphertext bytea not null,
  refresh_token_ciphertext bytea,
  encryption_key_version smallint not null default 1,
  token_type text,
  expires_at timestamptz,
  updated_at timestamptz not null default now()
);
alter table public.connector_credentials enable row level security;
revoke all on public.connector_credentials from anon, authenticated;
-- Aucune policy RLS sur les secrets : seul le role serveur PostgreSQL peut les lire.

create table public.connector_oauth_states (
  id uuid primary key default gen_random_uuid(),
  state_hash text not null unique,
  organization_id uuid not null references public.organizations(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  provider text not null,
  scope text not null check (scope in ('organization','personal')),
  expires_at timestamptz not null,
  consumed_at timestamptz,
  created_at timestamptz not null default now()
);
alter table public.connector_oauth_states enable row level security;
revoke all on public.connector_oauth_states from anon, authenticated;

alter table public.connector_connections enable row level security;
create policy connector_connections_read_member on public.connector_connections
for select to authenticated
using (
  public.is_active_org_member(organization_id)
  and (scope = 'organization' or owner_user_id = (select auth.uid()))
);
-- Les mutations passent exclusivement par FastAPI, qui applique les permissions métier.
grant select on public.connector_connections to authenticated;
create trigger connector_connections_set_updated_at before update on public.connector_connections
for each row execute function public.set_updated_at();
