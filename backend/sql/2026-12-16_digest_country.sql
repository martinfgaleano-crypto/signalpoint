-- Morning email by country (16 Dec 2026): the Colombian dollar, BanRep and Colombian story of the day go only to accounts
-- set to Colombia. null = no country picked (gets the US and world email). Applied by the founder in the Supabase SQL editor.
alter table public.digest_subs add column if not exists country text check (country in ('co','us'));
