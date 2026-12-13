alter table public.claude_codeur_runs
  add column if not exists proxy_requests integer not null default 0,
  add column if not exists proxy_input_bytes bigint not null default 0,
  add column if not exists proxy_output_tokens bigint not null default 0;

alter table public.claude_codeur_runs
  add constraint claude_codeur_proxy_requests_nonnegative check (proxy_requests >= 0),
  add constraint claude_codeur_proxy_input_nonnegative check (proxy_input_bytes >= 0),
  add constraint claude_codeur_proxy_output_nonnegative check (proxy_output_tokens >= 0);
