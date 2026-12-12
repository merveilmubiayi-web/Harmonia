-- Extend the encrypted connector vault for tenant-owned API-key MCP providers.
-- No credentials are inserted by this migration; secrets are added only by authenticated API calls.
alter table public.connector_connections
  drop constraint if exists connector_connections_provider_check;

alter table public.connector_connections
  add constraint connector_connections_provider_check
  check (provider = any (array[
    'google_drive'::text, 'gmail'::text, 'google_calendar'::text, 'microsoft_365'::text,
    'slack'::text, 'notion'::text, 'hubspot'::text, 'github'::text,
    'stripe'::text, 'flutterwave'::text, 'paystack'::text, 'llamaparse'::text,
    'tavily'::text, 'firecrawl'::text, 'apollo'::text, 'hunter'::text,
    'resend'::text, 'serper'::text, 'fal'::text, 'linkedin'::text, 'ayrshare'::text,
    'linear'::text, 'jira'::text, 'postgres_readonly'::text, 'e2b'::text
  ]));

comment on column public.connector_credentials.token_type is
  'OAuth token type or backend-only credential format marker; API key JSON credentials are encrypted in access_token_ciphertext.';
