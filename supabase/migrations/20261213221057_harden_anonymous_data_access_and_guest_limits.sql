-- Harden all organization-scoped RLS helpers against Supabase anonymous Auth sessions.
-- Anonymous Auth users carry the Postgres role "authenticated", so role-only policies
-- are not sufficient. The API verifier also rejects is_anonymous JWTs.
CREATE OR REPLACE FUNCTION public.is_active_org_member(target_org uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path TO ''
AS $function$
  select
    coalesce(((select auth.jwt()) ->> 'is_anonymous')::boolean, false) = false
    and (select auth.uid()) is not null
    and exists (
      select 1 from public.memberships m
      where m.organization_id = target_org
        and m.user_id = (select auth.uid())
        and m.status = 'active'
    );
$function$;

CREATE OR REPLACE FUNCTION public.has_org_role(target_org uuid, allowed_roles public.member_role[])
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path TO ''
AS $function$
  select
    coalesce(((select auth.jwt()) ->> 'is_anonymous')::boolean, false) = false
    and (select auth.uid()) is not null
    and exists (
      select 1 from public.memberships m
      where m.organization_id = target_org
        and m.user_id = (select auth.uid())
        and m.status = 'active'
        and m.role = any(allowed_roles)
    );
$function$;

-- Self-scoped profile policies must also reject anonymous Supabase sessions.
DROP POLICY IF EXISTS professional_profile_insert_self ON public.professional_profiles;
CREATE POLICY professional_profile_insert_self ON public.professional_profiles
  FOR INSERT TO authenticated
  WITH CHECK (
    coalesce(((select auth.jwt()) ->> 'is_anonymous')::boolean, false) = false
    AND user_id = (select auth.uid())
  );

DROP POLICY IF EXISTS professional_profile_select_self ON public.professional_profiles;
CREATE POLICY professional_profile_select_self ON public.professional_profiles
  FOR SELECT TO authenticated
  USING (
    coalesce(((select auth.jwt()) ->> 'is_anonymous')::boolean, false) = false
    AND user_id = (select auth.uid())
  );

DROP POLICY IF EXISTS professional_profile_update_self ON public.professional_profiles;
CREATE POLICY professional_profile_update_self ON public.professional_profiles
  FOR UPDATE TO authenticated
  USING (
    coalesce(((select auth.jwt()) ->> 'is_anonymous')::boolean, false) = false
    AND user_id = (select auth.uid())
  )
  WITH CHECK (
    coalesce(((select auth.jwt()) ->> 'is_anonymous')::boolean, false) = false
    AND user_id = (select auth.uid())
  );

DROP POLICY IF EXISTS profile_insert_self ON public.profiles;
CREATE POLICY profile_insert_self ON public.profiles
  FOR INSERT TO authenticated
  WITH CHECK (
    coalesce(((select auth.jwt()) ->> 'is_anonymous')::boolean, false) = false
    AND id = (select auth.uid())
  );

DROP POLICY IF EXISTS profile_select_self ON public.profiles;
CREATE POLICY profile_select_self ON public.profiles
  FOR SELECT TO authenticated
  USING (
    coalesce(((select auth.jwt()) ->> 'is_anonymous')::boolean, false) = false
    AND id = (select auth.uid())
  );

DROP POLICY IF EXISTS profile_update_self ON public.profiles;
CREATE POLICY profile_update_self ON public.profiles
  FOR UPDATE TO authenticated
  USING (
    coalesce(((select auth.jwt()) ->> 'is_anonymous')::boolean, false) = false
    AND id = (select auth.uid())
  )
  WITH CHECK (
    coalesce(((select auth.jwt()) ->> 'is_anonymous')::boolean, false) = false
    AND id = (select auth.uid())
  );

-- Private Storage objects also use direct membership joins; apply the same guard.
DROP POLICY IF EXISTS harmonia_attachment_read ON storage.objects;
CREATE POLICY harmonia_attachment_read ON storage.objects
  FOR SELECT TO authenticated
  USING (
    coalesce(((select auth.jwt()) ->> 'is_anonymous')::boolean, false) = false
    AND bucket_id = 'harmonia-attachments'
    AND EXISTS (
      SELECT 1
      FROM public.memberships m
      JOIN public.conversations c
        ON c.id = ((storage.foldername(objects.name))[2])::uuid
       AND c.organization_id = m.organization_id
      WHERE m.organization_id = ((storage.foldername(objects.name))[1])::uuid
        AND m.user_id = (select auth.uid())
        AND m.status = 'active'
    )
  );

DROP POLICY IF EXISTS harmonia_attachment_upload ON storage.objects;
CREATE POLICY harmonia_attachment_upload ON storage.objects
  FOR INSERT TO authenticated
  WITH CHECK (
    coalesce(((select auth.jwt()) ->> 'is_anonymous')::boolean, false) = false
    AND bucket_id = 'harmonia-attachments'
    AND (storage.foldername(name))[1] ~* '^[0-9a-f-]{36}$'
    AND (storage.foldername(name))[2] ~* '^[0-9a-f-]{36}$'
    AND (storage.foldername(name))[3] = ((select auth.uid()))::text
    AND EXISTS (
      SELECT 1
      FROM public.memberships m
      JOIN public.conversations c
        ON c.id = ((storage.foldername(objects.name))[2])::uuid
       AND c.organization_id = m.organization_id
      WHERE m.organization_id = ((storage.foldername(objects.name))[1])::uuid
        AND m.user_id = (select auth.uid())
        AND m.status = 'active'
    )
  );

DROP POLICY IF EXISTS harmonia_attachment_delete_owner ON storage.objects;
CREATE POLICY harmonia_attachment_delete_owner ON storage.objects
  FOR DELETE TO authenticated
  USING (
    coalesce(((select auth.jwt()) ->> 'is_anonymous')::boolean, false) = false
    AND bucket_id = 'harmonia-attachments'
    AND (storage.foldername(name))[3] = ((select auth.uid()))::text
    AND EXISTS (
      SELECT 1
      FROM public.memberships m
      JOIN public.conversations c
        ON c.id = ((storage.foldername(objects.name))[2])::uuid
       AND c.organization_id = m.organization_id
      WHERE m.organization_id = ((storage.foldername(objects.name))[1])::uuid
        AND m.user_id = (select auth.uid())
        AND m.status = 'active'
    )
  );

-- Store only opaque visitor fingerprints and daily counters; never chat text or PII.
CREATE TABLE IF NOT EXISTS public.public_guest_usage (
  visitor_hash text NOT NULL,
  usage_date date NOT NULL DEFAULT (timezone('utc', now()))::date,
  request_count integer NOT NULL DEFAULT 0,
  last_request_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT public_guest_usage_pk PRIMARY KEY (visitor_hash, usage_date),
  CONSTRAINT public_guest_usage_hash_length CHECK (length(visitor_hash) = 64),
  CONSTRAINT public_guest_usage_count_range CHECK (request_count BETWEEN 0 AND 5)
);
ALTER TABLE public.public_guest_usage ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.public_guest_usage FROM PUBLIC, anon, authenticated;
CREATE INDEX IF NOT EXISTS public_guest_usage_updated_idx
  ON public.public_guest_usage (updated_at);
