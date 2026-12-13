-- Keep SECURITY DEFINER RLS helpers out of the exposed public Data API schema.
CREATE SCHEMA IF NOT EXISTS private;
REVOKE ALL ON SCHEMA private FROM PUBLIC, anon;
GRANT USAGE ON SCHEMA private TO authenticated;

CREATE OR REPLACE FUNCTION private.is_active_org_member(target_org uuid)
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

CREATE OR REPLACE FUNCTION private.has_org_role(target_org uuid, allowed_roles public.member_role[])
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

GRANT EXECUTE ON FUNCTION private.is_active_org_member(uuid) TO authenticated;
GRANT EXECUTE ON FUNCTION private.has_org_role(uuid, public.member_role[]) TO authenticated;

-- Rewrite all public-schema RLS policies that depended on the old public helpers.
DO $migration$
DECLARE
  p record;
  using_expr text;
  check_expr text;
  role_list text;
  statement text;
BEGIN
  FOR p IN
    SELECT *
    FROM pg_policies
    WHERE schemaname = 'public'
      AND (
        coalesce(qual, '') LIKE '%is_active_org_member(%'
        OR coalesce(qual, '') LIKE '%has_org_role(%'
        OR coalesce(with_check, '') LIKE '%is_active_org_member(%'
        OR coalesce(with_check, '') LIKE '%has_org_role(%'
      )
  LOOP
    using_expr := p.qual;
    check_expr := p.with_check;
    IF using_expr IS NOT NULL THEN
      using_expr := replace(using_expr, 'is_active_org_member(', 'private.is_active_org_member(');
      using_expr := replace(using_expr, 'has_org_role(', 'private.has_org_role(');
    END IF;
    IF check_expr IS NOT NULL THEN
      check_expr := replace(check_expr, 'is_active_org_member(', 'private.is_active_org_member(');
      check_expr := replace(check_expr, 'has_org_role(', 'private.has_org_role(');
    END IF;

    role_list := array_to_string(p.roles, ', ');
    IF role_list = 'public' THEN
      role_list := 'PUBLIC';
    END IF;

    EXECUTE format('DROP POLICY %I ON %I.%I', p.policyname, p.schemaname, p.tablename);
    statement := format(
      'CREATE POLICY %I ON %I.%I AS %s FOR %s TO %s',
      p.policyname, p.schemaname, p.tablename, p.permissive, p.cmd, role_list
    );
    IF using_expr IS NOT NULL THEN
      statement := statement || format(' USING (%s)', using_expr);
    END IF;
    IF check_expr IS NOT NULL THEN
      statement := statement || format(' WITH CHECK (%s)', check_expr);
    END IF;
    EXECUTE statement;
  END LOOP;
END
$migration$;

REVOKE ALL ON FUNCTION public.is_active_org_member(uuid) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.has_org_role(uuid, public.member_role[]) FROM PUBLIC, anon, authenticated;
