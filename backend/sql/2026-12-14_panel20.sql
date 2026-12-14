-- Panel 14 dic 2026 (decisión de Martin): las lecciones 2 y 3 de cada curso quedan gratis para siempre.
-- Su texto vive en premium_content. Esta regla deja que cualquiera (con o sin cuenta) lea SOLO esas 18 filas.
-- Todo lo demás de premium_content sigue siendo solo para Pro. No borra ni cambia ningún dato.
-- Lo aplica el fundador en el editor SQL de Supabase.
drop policy if exists "free lessons for everyone" on public.premium_content;
create policy "free lessons for everyone" on public.premium_content for select to anon, authenticated
  using (id in ('lesson:col2','lesson:col3','lesson:cr2','lesson:cr3','lesson:tx2','lesson:tx3','lesson:st2','lesson:st3',
                'lesson:us2','lesson:us3','lesson:inv2','lesson:inv3','lesson:fed2','lesson:fed3','lesson:res2','lesson:res3',
                'lesson:fx2','lesson:fx3'));
-- Comprobación: debe decir 18 si todas existen.
select count(*) as lecciones_que_se_abren from public.premium_content
 where id in ('lesson:col2','lesson:col3','lesson:cr2','lesson:cr3','lesson:tx2','lesson:tx3','lesson:st2','lesson:st3',
              'lesson:us2','lesson:us3','lesson:inv2','lesson:inv3','lesson:fed2','lesson:fed3','lesson:res2','lesson:res3',
              'lesson:fx2','lesson:fx3');

-- Panel 14 dic 2026: el resumen de la mañana guarda qué versión de la política aceptó la persona al encenderlo
-- (la política lo promete en la sección 4). Agrega dos columnas vacías; no cambia ni borra datos.
alter table public.digest_subs add column if not exists consent_version text;
alter table public.digest_subs add column if not exists consent_at timestamptz;
select count(*) as columnas_nuevas from information_schema.columns
 where table_schema='public' and table_name='digest_subs' and column_name in ('consent_version','consent_at');
