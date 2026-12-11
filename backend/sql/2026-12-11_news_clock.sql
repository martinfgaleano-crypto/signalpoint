-- News clock (11 Dec 2026). GitHub starts the news robot's scheduled runs hours late or not at all: on 11 Dec none of
-- the daytime ones ran, so the site had no news from that day. Supabase calls the robot on time instead, twice a day:
-- 6:30 and 13:00 Bogotá (11:30 and 18:00 UTC). It only asks GitHub to start the workflow; the robot keeps its own
-- limits (two working runs a day, the money cap), so a repeated call costs nothing.
--
-- Before applying (the founder does it):
--   1. GitHub > Settings > Developer settings > Fine-grained tokens > Generate new token.
--      Repository access: only martinfgaleano-crypto/signalpoint. Permissions: Actions = Read and write. Nothing else.
--   2. Supabase > Project settings > Vault > Add new secret. Name: github_dispatch_token. Value: the token.
-- Then run this file in the SQL editor. To check: select * from cron.job_run_details order by start_time desc limit 5;
-- and net._http_response (status 204 means GitHub accepted the call). To stop it: select cron.unschedule('news-morning');
-- select cron.unschedule('news-afternoon');

create extension if not exists pg_cron;
create extension if not exists pg_net;

create or replace function public.news_tick() returns bigint
language plpgsql security definer set search_path = public, extensions, vault, net as $$
declare tok text;
begin
  select decrypted_secret into tok from vault.decrypted_secrets where name = 'github_dispatch_token' limit 1;
  if tok is null then raise exception 'github_dispatch_token is missing from the Vault'; end if;
  return net.http_post(
    url := 'https://api.github.com/repos/martinfgaleano-crypto/signalpoint/actions/workflows/news-drafts.yml/dispatches',
    headers := jsonb_build_object('Authorization', 'Bearer ' || tok, 'Accept', 'application/vnd.github+json',
                                  'X-GitHub-Api-Version', '2022-11-28', 'User-Agent', 'signalpoint-news-clock', 'Content-Type', 'application/json'),
    body := jsonb_build_object('ref', 'main', 'inputs', jsonb_build_object('tick', 'true')));
end $$;
revoke all on function public.news_tick() from public, anon, authenticated;

select cron.schedule('news-morning', '30 11 * * *', 'select public.news_tick()');
select cron.schedule('news-afternoon', '0 18 * * *', 'select public.news_tick()');
