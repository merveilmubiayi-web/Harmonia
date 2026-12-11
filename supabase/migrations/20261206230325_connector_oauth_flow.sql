-- Compatibilité avec les installations où les tables de connecteurs ont déjà été créées.
-- Sur une base neuve, la table est créée par 20261206233000_shared_personal_connectors.sql ;
-- l'ajout des colonnes est alors effectué par la migration postérieure dédiée.
do $$
begin
  if to_regclass('public.connector_oauth_states') is not null then
    alter table public.connector_oauth_states
      add column if not exists connection_id uuid references public.connector_connections(id) on delete cascade,
      add column if not exists code_verifier_ciphertext bytea,
      add column if not exists redirect_uri text;
    create index if not exists connector_oauth_states_expiry_idx
      on public.connector_oauth_states(expires_at);
    create index if not exists connector_connections_connected_by_idx
      on public.connector_connections(connected_by);
  end if;
end
$$;
