-- Lower the default recruitment alert threshold to 75%.
-- Preserve explicitly enabled watches and their user-selected thresholds.
alter table public.recruitment_watches alter column min_fit_score set default 75;
update public.recruitment_watches
set min_fit_score = 75, updated_at = clock_timestamp()
where enabled = false and min_fit_score = 90;
