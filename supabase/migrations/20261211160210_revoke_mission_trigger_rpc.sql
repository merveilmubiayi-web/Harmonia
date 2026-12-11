-- Trigger-only helper: prevent direct RPC execution through the exposed public schema.
-- The trigger remains installed and can continue to invoke the function.
revoke all on function public.set_default_mission_responsible() from public, anon, authenticated;
