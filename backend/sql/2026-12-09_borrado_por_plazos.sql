-- Signal Point · automatic deletion of old data, per the retention periods in the privacy policy (2026-12-09)
-- Applied by the founder in the Supabase SQL editor of the Signal Point project, before the policy goes live.
--   Pro waitlist ............ 12 months after sign-up
--   anonymous visit counts .. 13 months
--   AI question log ......... 90 days
-- Accounts, plans, portfolios and digest subscriptions are kept while the account exists (deleted on request).
-- Runs every day at 08:15 UTC (03:15 Bogotá) with pg_cron, which Supabase includes.

create extension if not exists pg_cron;

create or replace function public.sp_purge_old_data() returns void
language sql security definer set search_path = public as $$
  delete from public.waitlist where created_at < now() - interval '12 months';
  delete from public.events   where created_at < now() - interval '13 months';
  delete from public.ask_log  where created_at < now() - interval '90 days';
$$;

revoke all on function public.sp_purge_old_data() from public, anon, authenticated;

-- (Re)create the daily job; safe to run twice.
select cron.unschedule(jobid) from cron.job where jobname = 'sp-purge-old-data';
select cron.schedule('sp-purge-old-data', '15 8 * * *', 'select public.sp_purge_old_data()');

-- Check afterwards: select jobname, schedule, active from cron.job where jobname = 'sp-purge-old-data';
-- Undo: select cron.unschedule('sp-purge-old-data'); drop function public.sp_purge_old_data();
