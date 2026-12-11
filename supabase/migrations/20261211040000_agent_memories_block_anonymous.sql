-- Explicitly exclude anonymous Supabase Auth sessions from memory visibility.
drop policy if exists agent_memories_read_owner_or_member on public.agent_memories;
create policy agent_memories_read_owner_or_member
  on public.agent_memories for select to authenticated
  using (
    (select auth.uid()) is not null
    and coalesce((select (auth.jwt()->>'is_anonymous')::boolean), false) = false
    and (
      (scope='user' and user_id=(select auth.uid()))
      or (scope='organization' and public.is_active_org_member(organization_id))
    )
  );