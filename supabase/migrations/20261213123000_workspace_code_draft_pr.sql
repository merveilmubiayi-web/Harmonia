alter table public.workspace_code_drafts
  add column if not exists work_branch text,
  add column if not exists pull_request_url text;
