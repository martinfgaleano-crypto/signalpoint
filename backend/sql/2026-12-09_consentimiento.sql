-- Signal Point · consent on the Pro waitlist (2026-12-09)
-- Applied by the founder in the Supabase SQL editor BEFORE the consent-box code goes live:
-- the site starts sending consent_version with each waitlist email, and an insert with an
-- unknown column would fail.
-- Adds one nullable column. Rows saved before this have no value (they were saved before a policy existed).
-- Accounts (sign-in) need no change: the accepted version and time go into the user's metadata.

alter table public.waitlist add column if not exists consent_version text;

comment on column public.waitlist.consent_version is
  'Privacy policy version the person accepted when leaving the email; the time is created_at.';
