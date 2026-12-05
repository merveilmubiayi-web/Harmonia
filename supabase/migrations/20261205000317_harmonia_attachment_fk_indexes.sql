-- Index foreign keys used by organization-scoped attachment lookups and cleanup.
create index if not exists message_attachments_organization_idx
  on public.message_attachments(organization_id);

create index if not exists message_attachments_conversation_idx
  on public.message_attachments(conversation_id);

create index if not exists message_attachments_uploaded_by_idx
  on public.message_attachments(uploaded_by);
