alter table public.conversations
  add column if not exists archived_at timestamptz;

alter table public.messages
  add column if not exists created_by uuid references auth.users(id) on delete set null;

create index if not exists conversations_org_archived_updated_idx
  on public.conversations (organization_id, archived_at, updated_at desc);

create index if not exists messages_conversation_created_idx
  on public.messages (conversation_id, created_at, id);
