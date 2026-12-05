-- Private, organization-scoped file attachments for Harmonia conversations.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
  'harmonia-attachments',
  'harmonia-attachments',
  false,
  20971520,
  array[
    'application/pdf',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',\n    'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    'text/plain',
    'text/markdown',
    'text/csv',
    'application/json',
    'image/jpeg',
    'image/png',
    'image/webp'
  ]
)
on conflict (id) do update
set public = false,
    file_size_limit = excluded.file_size_limit,
    allowed_mime_types = excluded.allowed_mime_types;

create table if not exists public.message_attachments (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  conversation_id uuid not null references public.conversations(id) on delete cascade,
  message_id uuid not null references public.messages(id) on delete cascade,
  uploaded_by uuid not null references auth.users(id) on delete restrict,
  bucket_id text not null default 'harmonia-attachments',
  object_path text not null unique,
  file_name text not null check (char_length(file_name) between 1 and 255),
  mime_type text not null check (char_length(mime_type) between 1 and 160),
  size_bytes bigint not null check (size_bytes between 1 and 20971520),
  created_at timestamptz not null default now()
);

create index if not exists message_attachments_message_idx
  on public.message_attachments(message_id, created_at);

alter table public.message_attachments enable row level security;

drop policy if exists message_attachments_select_org_member on public.message_attachments;
create policy message_attachments_select_org_member
on public.message_attachments
for select to authenticated
using (public.is_active_org_member(organization_id));

grant select on public.message_attachments to authenticated;

-- Storage object paths: {organization_id}/{conversation_id}/{user_id}/{uuid}-{filename}
drop policy if exists harmonia_attachment_upload on storage.objects;
create policy harmonia_attachment_upload
on storage.objects
for insert to authenticated
with check (
  bucket_id = 'harmonia-attachments'
  and (storage.foldername(name))[1] ~* '^[0-9a-f-]{36}$'
  and (storage.foldername(name))[2] ~* '^[0-9a-f-]{36}$'
  and (storage.foldername(name))[3] = (select auth.uid())::text
  and exists (
    select 1
    from public.memberships m
    join public.conversations c
      on c.id = (storage.foldername(name))[2]::uuid
     and c.organization_id = m.organization_id
    where m.organization_id = (storage.foldername(name))[1]::uuid
      and m.user_id = (select auth.uid())
      and m.status = 'active'
  )
);

drop policy if exists harmonia_attachment_read on storage.objects;
create policy harmonia_attachment_read
on storage.objects
for select to authenticated
using (
  bucket_id = 'harmonia-attachments'
  and exists (
    select 1
    from public.memberships m
    join public.conversations c
      on c.id = (storage.foldername(name))[2]::uuid
     and c.organization_id = m.organization_id
    where m.organization_id = (storage.foldername(name))[1]::uuid
      and m.user_id = (select auth.uid())
      and m.status = 'active'
  )
);

drop policy if exists harmonia_attachment_delete_owner on storage.objects;
create policy harmonia_attachment_delete_owner
on storage.objects
for delete to authenticated
using (
  bucket_id = 'harmonia-attachments'
  and (storage.foldername(name))[3] = (select auth.uid())::text
  and exists (
    select 1
    from public.memberships m
    join public.conversations c
      on c.id = (storage.foldername(name))[2]::uuid
     and c.organization_id = m.organization_id
    where m.organization_id = (storage.foldername(name))[1]::uuid
      and m.user_id = (select auth.uid())
      and m.status = 'active'
  )
);
