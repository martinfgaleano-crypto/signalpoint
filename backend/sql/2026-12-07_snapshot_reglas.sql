-- REFERENCE ONLY. Do not run as a migration: everything below already exists in the live project.
-- Snapshot of the public schema's tables, row-level security and policies of Supabase project
-- nfygddhczgwdurwuzjya, read on 2026-12-07 with read-only queries (pg_policies, pg_class,
-- information_schema.columns, pg_proc, pg_trigger). No row data was read.
-- Purpose (roadmap S3b): keep the access rules in the repository so a change can be compared and restored.
-- Foreign keys, indexes and grants are not included. Migrations are applied by the founder.

-- ---------------------------------------------------------------- tables (columns as read)
create table if not exists public.profiles (
  user_id uuid not null,
  plan text not null default 'free',          -- 'free' | 'pro'; no client policy can change it
  created_at timestamptz not null default now()
);
create table if not exists public.premium_content (
  id text not null,
  body jsonb not null,
  updated_at timestamptz not null default now()
);
create table if not exists public.portfolios (
  user_id uuid not null default auth.uid(),
  data jsonb not null,
  updated_at timestamptz not null default now()
);
create table if not exists public.digest_subs (     -- see 2026-11-18_digest.sql
  user_id uuid not null,
  email text not null,
  lang text not null default 'es',
  watch text[] not null default '{}',
  enabled boolean not null default true,
  last_sent date,
  updated_at timestamptz not null default now()
);
create table if not exists public.ask_log (         -- see 2026-11-18_ask.sql
  id bigserial,
  user_id uuid not null,
  brief_id text,
  created_at timestamptz not null default now()
);
create table if not exists public.events (          -- anonymous page events, insert-only
  id bigint not null,
  created_at timestamptz not null default now(),
  name text not null,
  view text,
  aid text,
  lang text,
  ref text
);
create table if not exists public.waitlist (        -- Pro waitlist, insert-only
  id bigint not null,
  created_at timestamptz not null default now(),
  email text not null,
  lang text,
  source text,
  signed_in boolean default false
);

-- ---------------------------------------------------------------- row-level security (on for every table)
alter table public.ask_log         enable row level security;
alter table public.digest_subs     enable row level security;
alter table public.events          enable row level security;
alter table public.portfolios      enable row level security;
alter table public.premium_content enable row level security;
alter table public.profiles        enable row level security;
alter table public.waitlist        enable row level security;

-- ---------------------------------------------------------------- policies (all PERMISSIVE)
-- profiles: each signed-in user reads only their own row. No insert/update/delete policy:
-- nobody can change their plan from the browser.
create policy "own profile" on public.profiles for select to authenticated
  using ((select auth.uid()) = user_id);

-- premium_content: only a signed-in user whose plan is 'pro'.
create policy "pro reads premium" on public.premium_content for select to authenticated
  using (exists (select 1 from public.profiles p where p.user_id = (select auth.uid()) and p.plan = 'pro'));

-- portfolios: each user reads, creates and changes only their own. No delete policy.
create policy portfolios_select_own on public.portfolios for select to authenticated using (user_id = auth.uid());
create policy portfolios_insert_own on public.portfolios for insert to authenticated with check (user_id = auth.uid());
create policy portfolios_update_own on public.portfolios for update to authenticated
  using (user_id = auth.uid()) with check (user_id = auth.uid());

-- digest_subs: own row only (role "public", but auth.uid() is null for anonymous visitors). No delete
-- policy: unsubscribing is enabled = false.
create policy "digest own select" on public.digest_subs for select to public using (auth.uid() = user_id);
create policy "digest own insert" on public.digest_subs for insert to public with check (auth.uid() = user_id);
create policy "digest own update" on public.digest_subs for update to public
  using (auth.uid() = user_id) with check (auth.uid() = user_id);

-- events and waitlist: anyone may insert; nobody may read from outside.
create policy events_insert   on public.events   for insert to anon, authenticated with check (true);
create policy waitlist_insert on public.waitlist for insert to anon, authenticated with check (true);

-- ask_log: no policies; only the edge function (service role) reads and writes it.

-- ---------------------------------------------------------------- new accounts
CREATE OR REPLACE FUNCTION public.handle_new_user()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$ begin insert into public.profiles(user_id) values (new.id) on conflict do nothing; return new; end $function$;

CREATE TRIGGER on_auth_user_created AFTER INSERT ON auth.users FOR EACH ROW EXECUTE FUNCTION handle_new_user();
