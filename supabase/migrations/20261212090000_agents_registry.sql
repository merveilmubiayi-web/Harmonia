-- Dynamic, tenant-scoped specialist registry for Harmonia Agent Factory.
-- This migration is intentionally additive: existing agents and mission flows remain available.
create table if not exists public.agents_registry (
  id text primary key,
  organization_id uuid references public.organizations(id) on delete cascade,
  name text not null check (char_length(name) between 2 and 120),
  supervisor_description text not null check (char_length(supervisor_description) between 10 and 4000),
  system_prompt text not null check (char_length(system_prompt) between 20 and 30000),
  rag_collection_id text,
  allowed_mcp_servers jsonb not null default '[]'::jsonb
    check (jsonb_typeof(allowed_mcp_servers) = 'array'),
  requires_human_approval boolean not null default true,
  is_active boolean not null default true,
  execution_mode text not null default 'react'
    check (execution_mode in ('react', 'workflow', 'legacy')),
  workflow_key text,
  config jsonb not null default '{}'::jsonb
    check (jsonb_typeof(config) = 'object'),
  created_by uuid references auth.users(id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  check ((execution_mode = 'workflow' and workflow_key is not null) or execution_mode <> 'workflow')
);

-- Global templates and organization overrides have separate uniqueness domains.
create unique index if not exists agents_registry_global_key_idx
  on public.agents_registry (id) where organization_id is null;
create unique index if not exists agents_registry_org_key_idx
  on public.agents_registry (organization_id, id) where organization_id is not null;
create index if not exists agents_registry_org_active_idx
  on public.agents_registry (organization_id, is_active, name);

create or replace function public.agents_registry_set_updated_at()
returns trigger language plpgsql set search_path = ''
as $$
begin
  new.updated_at := clock_timestamp();
  return new;
end;
$$;

drop trigger if exists agents_registry_updated_at on public.agents_registry;
create trigger agents_registry_updated_at
before update on public.agents_registry
for each row execute function public.agents_registry_set_updated_at();

alter table public.agents_registry enable row level security;
-- No direct browser grants or policies: reads and writes go through authenticated FastAPI
-- endpoints, which enforce organization membership, role capability, and audit logging.
revoke all on public.agents_registry from anon, authenticated;

insert into public.agents_registry
  (id, organization_id, name, supervisor_description, system_prompt, allowed_mcp_servers,
   requires_human_approval, is_active, execution_mode)
values
  ('finance', null, 'Agent Finance & Facturation',
   'Devis, factures, suivi de paiements, rapprochement et extraction de reçus. Ne déclenche aucun paiement ni remboursement sans validation humaine.',
   'Tu es un spécialiste finance et facturation. Prépare des devis et factures à partir des seules données fournies, vérifie les calculs, distingue montants confirmés et estimations, et signale toute donnée manquante. Les paiements, remboursements et écritures financières restent soumis à validation humaine explicite.',
   '[]'::jsonb, true, true, 'react'),
  ('sdr', null, 'Agent Commercial & Prospection',
   'Qualification de prospects, recherche d’entreprises, analyse de sites, rédaction de campagnes et mise à jour CRM. Tout message sortant exige une approbation.',
   'Tu es un spécialiste commercial B2B. Qualifie les prospects à partir de sources vérifiables, personnalise les propositions sans inventer de données, respecte les règles anti-spam et prépare les e-mails comme brouillons. N’envoie aucun message et ne modifie aucun CRM sans approbation humaine.',
   '["tavily","firecrawl","hubspot","resend"]'::jsonb, true, true, 'react'),
  ('marketing', null, 'Agent Marketing & Contenu',
   'Veille concurrentielle, stratégie éditoriale, SEO, rédaction de contenus et préparation de visuels/publications.',
   'Tu es un spécialiste marketing digital. Construis des stratégies éditoriales et SEO mesurables, sépare les faits des hypothèses, respecte les droits d’auteur et prépare les publications. Toute publication externe ou dépense publicitaire exige une validation humaine.',
   '["serper","fal","linkedin"]'::jsonb, true, true, 'react'),
  ('support_ops', null, 'Agent Support & Opérations',
   'Réponses de support niveau 1/2 depuis la documentation, qualification de tickets et escalade des incidents.',
   'Tu es un spécialiste support et opérations. Réponds uniquement à partir de la documentation et des informations autorisées, protège les données personnelles, n’effectue aucune action de compte non autorisée et escalade les incidents incertains ou sensibles.',
   '["linear","jira","slack"]'::jsonb, true, true, 'react'),
  ('data_analyst', null, 'Agent Data Analyst & BI',
   'Analyse de données, requêtes analytiques en lecture seule, indicateurs, graphiques et rapports de gestion.',
   'Tu es un analyste de données. Utilise exclusivement des sources autorisées en lecture seule, vérifie les agrégations et les unités, explicite les hypothèses et limites, et ne modifie jamais les bases de données. N’expose aucune donnée personnelle inutile.',
   '["postgres_readonly","e2b"]'::jsonb, true, true, 'react')
on conflict (id) where organization_id is null do nothing;

comment on table public.agents_registry is
  'Registry of global specialist templates and organization-scoped agent configurations. Managed only by authenticated backend.';
comment on column public.agents_registry.allowed_mcp_servers is
  'Allowlist of MCP server keys; server-side catalog and capability policy remain authoritative.';
comment on column public.agents_registry.workflow_key is
  'Optional allowlisted backend workflow identifier for complex specialist subgraphs; never executable code.';
