-- AI TEAM — migration 3 : les fonctions SECURITY DEFINER ne doivent être exécutables
-- que par authenticated. Supabase accorde EXECUTE à anon par défaut privileges propre
-- au projet (pas via PUBLIC), ce que la migration précédente n'avait pas révoqué.
revoke execute on function public.is_active_org_member(uuid) from anon;
revoke execute on function public.has_org_role(uuid, public.member_role[]) from anon;

-- Empêche qu'une future fonction du schéma public hérite silencieusement du même défaut.
alter default privileges in schema public revoke execute on functions from anon;
