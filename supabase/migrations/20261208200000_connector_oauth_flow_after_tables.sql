-- Complète le schéma OAuth après la création des tables de connexions.
-- IF NOT EXISTS rend cette migration compatible avec les environnements où la migration
-- historique avait déjà été appliquée après la création manuelle des tables.
alter table public.connector_oauth_states
  add column if not exists connection_id uuid references public.connector_connections(id) on delete cascade,
  add column if not exists code_verifier_ciphertext bytea,
  add column if not exists redirect_uri text;

create index if not exists connector_oauth_states_expiry_idx
  on public.connector_oauth_states(expires_at);
create index if not exists connector_connections_connected_by_idx
  on public.connector_connections(connected_by);
