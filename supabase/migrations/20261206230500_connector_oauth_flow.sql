alter table public.connector_oauth_states
  add column connection_id uuid references public.connector_connections(id) on delete cascade,
  add column code_verifier_ciphertext bytea,
  add column redirect_uri text;
create index connector_oauth_states_expiry_idx on public.connector_oauth_states(expires_at);
create index connector_connections_connected_by_idx on public.connector_connections(connected_by);
