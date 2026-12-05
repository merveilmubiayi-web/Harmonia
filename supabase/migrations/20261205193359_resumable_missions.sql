-- Allow an interrupted mission to retain its state and resume later.
alter type public.mission_status add value if not exists 'paused' after 'cancelled';
