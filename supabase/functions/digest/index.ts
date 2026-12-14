// Supabase Edge Function "digest": builds each subscriber's morning email from the published briefs and market closes.
// Called on a schedule with the header x-digest-secret = DIGEST_SECRET. Sends through Resend only when RESEND_API_KEY
// and DIGEST_FROM are set; otherwise it returns what it would send (dry run), so it can be checked first.
// Each email carries a one-click unsubscribe link (GET or POST ?unsub=<user_id>&t=<HMAC>), signed with DIGEST_SECRET,
// so a reader can stop it without signing in. Deploy with verify_jwt = false (supabase/config.toml): the send path
// still requires the secret header, and the unsubscribe path only accepts a valid signature.
// Results never include readers' email addresses.
import { createClient } from "npm:@supabase/supabase-js@2.45.4";
const RAW = "https://raw.githubusercontent.com/martinfgaleano-crypto/signalpoint";
const SITE = "https://signalpointnews.com/";
const FN = (Deno.env.get("SUPABASE_URL") ?? "") + "/functions/v1/digest";
async function sign(id: string) {
  const k = await crypto.subtle.importKey("raw", new TextEncoder().encode(Deno.env.get("DIGEST_SECRET") ?? ""), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const b = new Uint8Array(await crypto.subtle.sign("HMAC", k, new TextEncoder().encode("unsub:" + id)));
  return Array.from(b.slice(0, 16), (x) => x.toString(16).padStart(2, "0")).join("");
}
const unsubUrl = async (id: string) => `${FN}?unsub=${encodeURIComponent(id)}&t=${await sign(id)}`;
function page(lang: string, ok: boolean) {
  const en = lang === "en";
  const msg = ok ? (en ? "Done: you will not get the morning summary anymore. You can turn it on again in your account." : "Listo: ya no recibirás el resumen de la mañana. Puedes volver a activarlo en tu cuenta.")
    : (en ? "This link is not valid. Turn the summary off in your account, or reply to the email." : "Este enlace no es válido. Apaga el resumen en tu cuenta o responde el correo.");
  return new Response(`<!DOCTYPE html><html lang="${en ? "en" : "es"}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SignalPoint</title><body style="font-family:-apple-system,Segoe UI,Inter,sans-serif;max-width:520px;margin:60px auto;padding:0 20px;color:#111"><p style="font-weight:700">SignalPoint</p><p style="font-size:18px;line-height:1.5">${msg}</p><p><a href="${SITE}" style="color:#2F5BFF">${en ? "Open SignalPoint" : "Abrir SignalPoint"}</a></p></body></html>`, { status: ok ? 200 : 400, headers: { "Content-Type": "text/html; charset=utf-8" } });
}
const esc = (s: unknown) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));
type Brief = { id: string; title: string; summary: string; eventDate: string; source?: { name?: string }; tags?: string[]; es?: { title?: string; summary?: string } };
type Market = { id?: string; name?: string; name_es?: string; series?: [string, number][]; decimals?: number; prefix?: string };
const NAMES: Record<string, [string, string]> = { usdcop: ["Dollar in pesos (TRM)", "Dólar en pesos (TRM)"], colcap: ["Colombian stocks", "Acciones colombianas"], sp500: ["S&P 500", "S&P 500"], nasdaq: ["Nasdaq", "Nasdaq"], dow: ["Dow Jones", "Dow Jones"], us10y: ["10-year Treasury yield", "Bono del Tesoro a 10 años"], brent: ["Brent oil", "Petróleo Brent"], btc: ["Bitcoin", "Bitcoin"], eurusd: ["Euro in dollars", "Euro en dólares"] };

function line(id: string, m: Market, lang: string) {
  const s = m.series ?? []; if (s.length < 2) return "";
  const a = s[s.length - 2][1], b = s[s.length - 1][1], ch = (b / a - 1) * 100;
  const n = (NAMES[id] ?? [m.name ?? id, m.name_es ?? m.name ?? id])[lang === "en" ? 0 : 1];
  const v = b.toLocaleString(lang === "en" ? "en-US" : "es-CO", { maximumFractionDigits: m.decimals ?? 2 });
  const c = (ch >= 0 ? "▲ +" : "▼ ") + ch.toFixed(2).replace(".", lang === "en" ? "." : ",") + "%";
  return `<tr><td style="padding:6px 0">${esc(n)}</td><td style="padding:6px 0;text-align:right">${esc((m.prefix ?? "") + v)}</td><td style="padding:6px 0 6px 12px;text-align:right;color:${ch >= 0 ? "#0E7A37" : "#B42318"}">${c}</td></tr>`;
}
function email(lang: string, watch: string[], briefs: Brief[], markets: Record<string, Market>, unsub: string) {
  const en = lang === "en", ids = (watch.length ? watch : ["usdcop", "colcap", "sp500", "brent"]).filter((i) => markets[i]).slice(0, 6);
  const top = briefs.slice(0, 4).map((b) => {
    const t = en ? b.title : (b.es?.title ?? b.title), s = en ? b.summary : (b.es?.summary ?? b.summary);
    return `<div style="margin:0 0 18px"><a href="${SITE}#briefing" style="color:#111;font-weight:700;font-size:16px;text-decoration:none">${esc(t)}</a><p style="margin:4px 0 0;color:#444;font-size:14px;line-height:1.5">${esc(s.split(". ")[0])}.</p><p style="margin:4px 0 0;color:#777;font-size:12px">${esc(b.source?.name ?? "")}</p></div>`;
  }).join("");
  const subject = en ? `Your markets this morning: ${briefs[0]?.title ?? "SignalPoint"}` : `Tus mercados esta mañana: ${briefs[0]?.es?.title ?? briefs[0]?.title ?? "SignalPoint"}`;
  const html = `<div style="font-family:-apple-system,Segoe UI,Inter,sans-serif;max-width:560px;margin:0 auto;padding:24px;color:#111">
<p style="margin:0 0 4px;font-weight:700">SignalPoint</p><h1 style="font-size:22px;margin:0 0 16px">${en ? "Your morning, in one minute" : "Tu mañana, en un minuto"}</h1>
<table style="width:100%;border-collapse:collapse;font-size:14px;margin:0 0 20px">${ids.map((i) => line(i, markets[i], lang)).join("")}</table>
<h2 style="font-size:15px;margin:0 0 10px">${en ? "The news behind the numbers" : "Las noticias detrás de los números"}</h2>${top}
<p style="margin:20px 0"><a href="${SITE}" style="background:#2F5BFF;color:#fff;padding:12px 18px;border-radius:999px;text-decoration:none;font-weight:600">${en ? "Open SignalPoint" : "Abrir SignalPoint"}</a></p>
<p style="color:#777;font-size:12px;line-height:1.5">${en ? "Last market closes, not real time. Not investment advice. You get this because you turned on the morning summary." : "Últimos cierres, no tiempo real. No es asesoría de inversión. Lo recibes porque activaste el resumen de la mañana."} <a href="${esc(unsub)}" style="color:#777">${en ? "Unsubscribe" : "Darme de baja"}</a></p></div>`;
  return { subject, html };
}
Deno.serve(async (req) => {
  const u = new URL(req.url), uid = u.searchParams.get("unsub");
  if (uid !== null) {
    const ok = !!Deno.env.get("DIGEST_SECRET") && /^[0-9a-f-]{36}$/.test(uid) && u.searchParams.get("t") === await sign(uid);
    if (!ok) return page("es", false);
    const admin = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, { auth: { persistSession: false } });
    const { data } = await admin.from("digest_subs").update({ enabled: false, updated_at: new Date().toISOString() }).eq("user_id", uid).select("lang");
    return page(data?.[0]?.lang ?? "es", true);
  }
  if (req.headers.get("x-digest-secret") !== Deno.env.get("DIGEST_SECRET") || !Deno.env.get("DIGEST_SECRET")) return new Response("forbidden", { status: 403 });
  const admin = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, { auth: { persistSession: false } });
  const [lb, lm] = await Promise.all([fetch(`${RAW}/drafts/live/briefs-live.json`).then((r) => r.json()).catch(() => ({ briefs: [] })), fetch(`${RAW}/data/markets-live.json`).then((r) => r.json()).catch(() => ({}))]);
  const briefs: Brief[] = (lb.briefs ?? []).filter((b: Brief) => !(lb.retracted ?? []).includes(b.id));
  const markets: Record<string, Market> = lm.markets ?? lm;
  const today = new Date().toISOString().slice(0, 10);
  const key = Deno.env.get("RESEND_API_KEY"), from = Deno.env.get("DIGEST_FROM");
  // Test mode (step 1 of the plan to get readers to pay): ?mode=test sends ONE email to the founder's own address,
  // set only as the secret DIGEST_TEST_TO. It never reads or writes the subscriber list, so it cannot reach a reader.
  // The reply carries only the status code: the GitHub log is public, and Resend errors can include the address.
  if (u.searchParams.get("mode") === "test") {
    const to = Deno.env.get("DIGEST_TEST_TO");
    if (!to) return new Response(JSON.stringify({ test: true, error: "DIGEST_TEST_TO is not set" }), { status: 400, headers: { "Content-Type": "application/json" } });
    const m = email("es", [], briefs, markets, SITE);
    if (!key || !from) return new Response(JSON.stringify({ test: true, subject: m.subject, dry_run: true }), { headers: { "Content-Type": "application/json" } });
    const r = await fetch("https://api.resend.com/emails", { method: "POST", headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" }, body: JSON.stringify({ from, to, subject: "[Prueba] " + m.subject, html: m.html }) });
    return new Response(JSON.stringify({ test: true, sent: r.ok ? 1 : 0, status: r.status }), { status: r.ok ? 200 : 502, headers: { "Content-Type": "application/json" } });
  }
  // Readers: only those who turned it on AND accepted the privacy policy when they did (consent_version, Dec 14, 2026).
  // Someone who turned it on before the consent box existed is not emailed until they turn it on again with the box.
  const due = () => admin.from("digest_subs").select("*").eq("enabled", true).not("consent_version", "is", null).or(`last_sent.is.null,last_sent.lt.${today}`);
  // ?mode=dry: counts only, nothing sent and nothing written. The reply has no addresses or ids (the GitHub log is public).
  if (u.searchParams.get("mode") === "dry") {
    const [{ count: send }, { count: noConsent }] = await Promise.all([
      admin.from("digest_subs").select("user_id", { count: "exact", head: true }).eq("enabled", true).not("consent_version", "is", null).or(`last_sent.is.null,last_sent.lt.${today}`),
      admin.from("digest_subs").select("user_id", { count: "exact", head: true }).eq("enabled", true).is("consent_version", null)]);
    return new Response(JSON.stringify({ dry: true, would_send: send ?? 0, on_without_consent: noConsent ?? 0, sender_ready: !!(key && from) }), { headers: { "Content-Type": "application/json" } });
  }
  const { data: subs } = await due().limit(500);
  const out: unknown[] = [];
  for (const s of subs ?? []) {
    const unsub = await unsubUrl(s.user_id);
    const m = email(s.lang, s.watch ?? [], briefs, markets, unsub);
    if (!key || !from) { out.push({ subject: m.subject, dry_run: true }); continue; }
    const r = await fetch("https://api.resend.com/emails", { method: "POST", headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" }, body: JSON.stringify({ from, to: s.email, subject: m.subject, html: m.html, headers: { "List-Unsubscribe": `<${unsub}>`, "List-Unsubscribe-Post": "List-Unsubscribe=One-Click" } }) });
    if (r.ok) await admin.from("digest_subs").update({ last_sent: today }).eq("user_id", s.user_id);
    out.push({ status: r.status });
  }
  return new Response(JSON.stringify({ sent: out.length, results: out.slice(0, 50) }), { headers: { "Content-Type": "application/json" } });
});
