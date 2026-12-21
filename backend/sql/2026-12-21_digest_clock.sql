-- Morning email clock (21 Dec 2026). GitHub started the 7:00 morning email between 12:00 and 15:30 Bogotá (16-18 Dec),
-- the same delay the news robot had. The news clock (2026-12-11_news_clock.sql) has called GitHub on the dot since
-- 11 Dec, so the morning email uses it too: at 6:55 Bogotá (11:55 UTC), Monday to Friday, Supabase asks GitHub to start
-- the two email workflows. It only asks GitHub to start them; each workflow keeps its own limits (the test email at most
-- once a day; readers only when DIGEST_LIVE = 1, each at most once a day). While the readers' workflow is switched off,
-- GitHub refuses that call (status 422) and nothing happens.
--
-- Needs the github_dispatch_token secret already in the Vault (added for the news clock). The founder runs this file in
-- the SQL editor. To check: select * from cron.job_run_details order by start_time desc limit 5; and
-- select status_code from net._http_response order by created desc limit 4; (204 = GitHub accepted).
-- To stop it: select cron.unschedule('digest-morning');

create or replace function public.digest_tick() returns void
language plpgsql security definer set search_path = public, extensions, vault, net as $$
declare tok text; h jsonb;
begin
  select decrypted_secret into tok from vault.decrypted_secrets where name = 'github_dispatch_token' limit 1;
  if tok is null then raise exception 'github_dispatch_token is missing from the Vault'; end if;
  h := jsonb_build_object('Authorization', 'Bearer ' || tok, 'Accept', 'application/vnd.github+json',
                          'X-GitHub-Api-Version', '2022-11-28', 'User-Agent', 'signalpoint-digest-clock', 'Content-Type', 'application/json');
  perform net.http_post(
    url := 'https://api.github.com/repos/martinfgaleano-crypto/signalpoint/actions/workflows/digest-test.yml/dispatches',
    headers := h, body := jsonb_build_object('ref', 'main', 'inputs', jsonb_build_object('tick', 'true')));
  perform net.http_post(
    url := 'https://api.github.com/repos/martinfgaleano-crypto/signalpoint/actions/workflows/digest.yml/dispatches',
    headers := h, body := jsonb_build_object('ref', 'main', 'inputs', jsonb_build_object('tick', 'true', 'mode', 'live')));
end $$;
revoke all on function public.digest_tick() from public, anon, authenticated;

select cron.schedule('digest-morning', '55 11 * * 1-5', 'select public.digest_tick()');
