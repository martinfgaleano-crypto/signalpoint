-- Signal Point · visit report (read-only; changes nothing).
-- Paste into the Supabase SQL editor of the Signal Point project and press Run.
-- Reads public.events, which holds anonymous page events: a random browser id (aid),
-- the event name, the section, the language and the referring site. No emails, no IPs.
-- Days are counted in Bogotá time. Browsers marked with ?notrack=1 never send events.

-- 1) Visitors per day (last 30 days)
select (created_at at time zone 'America/Bogota')::date as dia,
       count(distinct aid) as visitantes,
       count(*) filter (where name = 'visit') as visitas
from public.events
where created_at > now() - interval '30 days'
group by 1 order by 1 desc;

-- 2) Do they come back? For each first-visit day: how many came back the next day and within 7 days
with first_day as (
  select aid, min((created_at at time zone 'America/Bogota')::date) as d0
  from public.events where aid <> '' group by aid
), days as (
  select distinct aid, (created_at at time zone 'America/Bogota')::date as d
  from public.events where aid <> ''
)
select f.d0 as primer_dia,
       count(*) as nuevos,
       count(*) filter (where exists (select 1 from days x where x.aid = f.aid and x.d = f.d0 + 1)) as volvieron_al_dia_siguiente,
       count(*) filter (where exists (select 1 from days x where x.aid = f.aid and x.d between f.d0 + 1 and f.d0 + 7)) as volvieron_en_7_dias
from first_day f
where f.d0 > current_date - 30
group by 1 order by 1 desc;

-- 3) Sections people open (last 7 days)
select coalesce(nullif(view, ''), '(sin sección)') as seccion, count(*) as veces, count(distinct aid) as visitantes
from public.events
where created_at > now() - interval '7 days' and name = 'view'
group by 1 order by 2 desc;

-- 4) Where they come from (last 30 days)
select coalesce(nullif(ref, ''), '(directo)') as viene_de, count(distinct aid) as visitantes
from public.events
where created_at > now() - interval '30 days' and name = 'visit'
group by 1 order by 2 desc limit 20;
