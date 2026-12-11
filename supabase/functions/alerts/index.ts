// Supabase Edge Function "alerts": the Pro "dollar alert" (avisos a tu medida, decided by Martin on 10 Dec 2026).
// Once a day it compares the last two official TRM values (data branch, markets-live.json, series "usdcop") with the
// number each reader left on the Pro waitlist, and emails the readers whose number was crossed that day.
// Safety, in order:
//   1. Every call needs the header x-digest-secret = DIGEST_SECRET (same secret as the morning summary).
//   2. ?mode=test sends ONE sample alert to DIGEST_TEST_TO (the founder) and never reads the waitlist.
//   3. Readers only get an email when ALERTS_LIVE = "1" AND RESEND_API_KEY and DIGEST_FROM are set. Otherwise it is a
//      dry run that only returns counts. ALERTS_LIVE is switched on by the founder, never by code.
//   4. Replies and logs never contain an email address; each email has a one-click "stop this alert" link signed with
//      DIGEST_SECRET (GET ?stop=<row id>&t=<HMAC>), which turns the row's number into "fx:off".
// No AI calls. Deploy with verify_jwt = false (supabase/config.toml) so the stop link works without signing in.
import { createClient } from "npm:@supabase/supabase-js@2.45.4";
import { parseFx, crossed, lastTwo, latestByEmail, stopSource } from "./fx.js";
const RAW = "https://raw.githubusercontent.com/martinfgaleano-crypto/signalpoint/data/markets-live.json";
const SITE = "https://martinfgaleano-crypto.github.io/signalpoint/";
const FN = (Deno.env.get("SUPABASE_URL") ?? "") + "/functions/v1/alerts";
const json = (o: unknown, status = 200) => new Response(JSON.stringify(o), { status, headers: { "Content-Type": "application/json" } });
async function sign(id: string) {
  const k = await crypto.subtle.importKey("raw", new TextEncoder().encode(Deno.env.get("DIGEST_SECRET") ?? ""), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const b = new Uint8Array(await crypto.subtle.sign("HMAC", k, new TextEncoder().encode("fxstop:" + id)));
  return Array.from(b.slice(0, 16), (x) => x.toString(16).padStart(2, "0")).join("");
}
const esc = (s: unknown) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));
const pesos = (n: number, en: boolean) => "$" + n.toLocaleString(en ? "en-US" : "es-CO", { maximumFractionDigits: 2 });
const day = (iso: string, en: boolean) => new Date(iso + "T12:00:00Z").toLocaleDateString(en ? "en-US" : "es-CO", { day: "numeric", month: "long", timeZone: "UTC" });
function page(en: boolean, ok: boolean) {
  const msg = ok ? (en ? "Done: you will not get the dollar alert anymore. You can leave a new number on the Plans page." : "Listo: ya no recibirás el aviso del dólar. Puedes dejar un número nuevo en la página de Planes.")
    : (en ? "This link is not valid. Reply to the email and we will stop it." : "Este enlace no es válido. Responde el correo y lo apagamos.");
  return new Response(`<!DOCTYPE html><html lang="${en ? "en" : "es"}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SignalPoint</title><body style="font-family:-apple-system,Segoe UI,Inter,sans-serif;max-width:520px;margin:60px auto;padding:0 20px;color:#111"><p style="font-weight:700">SignalPoint</p><p style="font-size:18px;line-height:1.5">${msg}</p><p><a href="${SITE}" style="color:#2F5BFF">${en ? "Open SignalPoint" : "Abrir SignalPoint"}</a></p></body></html>`, { status: ok ? 200 : 400, headers: { "Content-Type": "text/html; charset=utf-8" } });
}
type Pt = [string, number];
function email(en: boolean, a: { dir: string; n: number }, prev: Pt, cur: Pt, stop: string, src: { name?: string; url?: string }) {
  const up = a.dir === "up";
  const subject = en ? `The dollar ${up ? "rose above" : "fell below"} your number: ${pesos(cur[1], en)}` : `El dólar ${up ? "subió de" : "bajó de"} tu número: ${pesos(cur[1], en)}`;
  const html = `<div style="font-family:-apple-system,Segoe UI,Inter,sans-serif;max-width:560px;margin:0 auto;padding:24px;color:#111">
<p style="margin:0 0 4px;font-weight:700">SignalPoint</p><h1 style="font-size:22px;margin:0 0 14px">${esc(subject)}</h1>
<p style="font-size:16px;line-height:1.5;margin:0 0 10px">${en ? `You asked us to tell you if the dollar went ${up ? "above" : "below"} <b>${pesos(a.n, en)}</b>.` : `Nos pediste avisarte si el dólar ${up ? "subía de" : "bajaba de"} <b>${pesos(a.n, en)}</b>.`}</p>
<table style="width:100%;border-collapse:collapse;font-size:15px;margin:0 0 16px"><tr><td style="padding:6px 0;color:#555">${en ? "TRM for " : "TRM del "}${esc(day(prev[0], en))}</td><td style="text-align:right">${pesos(prev[1], en)}</td></tr><tr><td style="padding:6px 0;font-weight:700">${en ? "TRM for " : "TRM del "}${esc(day(cur[0], en))}</td><td style="text-align:right;font-weight:700">${pesos(cur[1], en)}</td></tr></table>
<p style="margin:0 0 18px"><a href="${SITE}herramientas/dolares-a-pesos.html${en ? "?lang=en" : ""}" style="background:#2F5BFF;color:#fff;padding:12px 18px;border-radius:999px;text-decoration:none;font-weight:600">${en ? "How many pesos actually arrive" : "Cuántos pesos te llegan de verdad"}</a></p>
<p style="color:#777;font-size:12px;line-height:1.5">${en ? "Source" : "Fuente"}: ${src.url ? `<a href="${esc(src.url)}" style="color:#777">${esc(src.name ?? "TRM")}</a>` : esc(src.name ?? "TRM")}. ${en ? "Official rate checked once a day, not real time. This is not a recommendation to buy or sell dollars." : "Precio oficial revisado una vez al día, no en tiempo real. No es una recomendación de comprar o vender dólares."} <a href="${esc(stop)}" style="color:#777">${en ? "Stop this alert" : "Dejar de recibir este aviso"}</a></p></div>`;
  return { subject, html };
}
Deno.serve(async (req) => {
  const u = new URL(req.url), sid = u.searchParams.get("stop");
  const admin = () => createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, { auth: { persistSession: false } });
  if (sid !== null) {
    const ok = !!Deno.env.get("DIGEST_SECRET") && /^\d{1,18}$/.test(sid) && u.searchParams.get("t") === await sign(sid);
    if (!ok) return page(false, false);
    const db = admin(), { data } = await db.from("waitlist").select("source,lang").eq("id", sid).limit(1);
    if (data?.[0]) await db.from("waitlist").update({ source: stopSource(data[0].source) }).eq("id", sid);
    return page(data?.[0]?.lang === "en", true);
  }
  if (!Deno.env.get("DIGEST_SECRET") || req.headers.get("x-digest-secret") !== Deno.env.get("DIGEST_SECRET")) return new Response("forbidden", { status: 403 });
  const lm = await fetch(RAW).then((r) => r.json()).catch(() => null), m = lm && (lm.markets ?? lm).usdcop;
  const two = lastTwo(m?.series);
  if (!two) return json({ error: "no TRM data" }, 502);
  const { prev, cur } = two as { prev: Pt; cur: Pt };
  const key = Deno.env.get("RESEND_API_KEY"), from = Deno.env.get("DIGEST_FROM");
  const send = (to: string, mm: { subject: string; html: string }, stop: string) => fetch("https://api.resend.com/emails", { method: "POST", headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
    body: JSON.stringify({ from, to, subject: mm.subject, html: mm.html, headers: { "List-Unsubscribe": `<${stop}>`, "List-Unsubscribe-Post": "List-Unsubscribe=One-Click" } }) });
  if (u.searchParams.get("mode") === "test") {
    const to = Deno.env.get("DIGEST_TEST_TO");
    if (!to) return json({ test: true, error: "DIGEST_TEST_TO is not set" }, 400);
    const a = { dir: "up", n: Math.floor(cur[1] / 50) * 50 }, mm = email(false, a, prev, cur, SITE, m.source ?? {});
    if (!key || !from) return json({ test: true, subject: mm.subject, dry_run: true });
    const r = await send(to, { subject: "[Prueba] " + mm.subject, html: mm.html }, SITE);
    return json({ test: true, sent: r.ok ? 1 : 0, status: r.status }, r.ok ? 200 : 502);
  }
  // Only fresh data: if the newest TRM is more than 3 days old, nothing new can have crossed.
  if ((Date.now() - Date.parse(cur[0] + "T12:00:00Z")) / 864e5 > 3) return json({ skipped: "TRM older than 3 days", trm_date: cur[0] });
  const db = admin(), { data: rows, error } = await db.from("waitlist").select("id,email,lang,source").like("source", "%fx:%").order("id", { ascending: true }).limit(5000);
  if (error) return json({ error: "could not read the waitlist" }, 502);
  const live = Deno.env.get("ALERTS_LIVE") === "1" && !!key && !!from;
  let checked = 0, hit = 0, sent = 0, failed = 0;
  for (const r of latestByEmail(rows)) {
    const a = parseFx(r.source); if (!a) continue; checked++;
    if (!crossed(a, prev[1], cur[1])) continue; hit++;
    if (!live) continue;
    const stop = `${FN}?stop=${r.id}&t=${await sign(String(r.id))}`, en = r.lang === "en";
    const res = await send(r.email, email(en, a, prev, cur, stop, m.source ?? {}), stop);
    if (res.ok) sent++; else failed++;
  }
  return json({ trm: { prev: prev[0], cur: cur[0] }, checked, crossed: hit, sent, failed, dry_run: !live });
});
