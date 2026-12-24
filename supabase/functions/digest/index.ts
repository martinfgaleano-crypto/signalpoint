// Supabase Edge Function "digest": builds each subscriber's morning email from the published briefs and market closes.
// Called on a schedule with the header x-digest-secret = DIGEST_SECRET. Sends through Resend only when RESEND_API_KEY
// and DIGEST_FROM are set; otherwise it returns what it would send (dry run), so it can be checked first.
// Each email carries a one-click unsubscribe link (GET or POST ?unsub=<user_id>&t=<HMAC>), signed with DIGEST_SECRET,
// so a reader can stop it without signing in. Deploy with verify_jwt = false (supabase/config.toml): the send path
// still requires the secret header, and the unsubscribe path only accepts a valid signature.
// Results never include readers' email addresses.
import { createClient } from "npm:@supabase/supabase-js@2.45.4";
// The email itself (plan of 16 Dec 2026): mail.js, with the site's "what it means for you" rules copied into meaning.js
// by tools/sync_meaning.mjs. Preview it with: node tools/digest_preview.mjs
import { email, bogotaToday } from "./mail.js";
import { sendAll } from "./send.js";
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
type Brief = { id: string; title: string; summary: string; eventDate: string; private?: boolean };
type Sub = { user_id: string; lang: string; watch?: string[]; country?: string | null; last_sent: string | null };
type Market = { series?: [string, number][] };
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
  const opts = { stats: lm.stats ?? {}, today: bogotaToday(), published: lb.published ?? {} };
  const key = Deno.env.get("RESEND_API_KEY"), from = Deno.env.get("DIGEST_FROM");
  // Test mode (step 1 of the plan to get readers to pay): ?mode=test sends ONE email to the founder's own address,
  // set only as the secret DIGEST_TEST_TO. It never reads or writes the subscriber list, so it cannot reach a reader.
  // The reply carries only the status code: the GitHub log is public, and Resend errors can include the address.
  if (u.searchParams.get("mode") === "test") {
    const to = Deno.env.get("DIGEST_TEST_TO");
    if (!to) return new Response(JSON.stringify({ test: true, error: "DIGEST_TEST_TO is not set" }), { status: 400, headers: { "Content-Type": "application/json" } });
    // ?country=co shows the founder the Colombian version; without it, the version for an account with no country.
    const c = u.searchParams.get("country");
    const m = email("es", [], briefs, markets, SITE, { ...opts, country: c === "co" || c === "us" ? c : null });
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
  const { data: subs, error: listError } = await due().order("user_id").limit(500);
  if (listError) return new Response(JSON.stringify({ sent: 0, failed: 1, error: "list" }), { status: 500, headers: { "Content-Type": "application/json" } });
  const r = await sendAll(subs ?? [], {
    // The address comes from the reader's own account, never from digest_subs.email: a signed-in user can write that
    // column, so it could name somebody else. Only confirmed addresses are used.
    address: async (id: string) => { const { data } = await admin.auth.admin.getUserById(id); return data?.user?.email_confirmed_at ? data.user.email ?? null : null; },
    // Takes today's turn before sending, so two runs at once (the clock and GitHub's backup) cannot email anyone twice.
    claim: async (id: string) => { const { data } = await admin.from("digest_subs").update({ last_sent: today }).eq("user_id", id).eq("enabled", true).or(`last_sent.is.null,last_sent.lt.${today}`).select("user_id"); return !!data?.length; },
    release: async (id: string, before: string | null) => { await admin.from("digest_subs").update({ last_sent: before }).eq("user_id", id).eq("last_sent", today); },
    send: async (s: Sub, to: string) => {
      const unsub = await unsubUrl(s.user_id);
      const m = email(s.lang, s.watch ?? [], briefs, markets, unsub, { ...opts, country: s.country ?? null });
      const res = await fetch("https://api.resend.com/emails", { method: "POST", headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" }, body: JSON.stringify({ from, to, subject: m.subject, html: m.html, headers: { "List-Unsubscribe": `<${unsub}>`, "List-Unsubscribe-Post": "List-Unsubscribe=One-Click" } }) });
      return res.status;
    },
    ready: !!(key && from),
  });
  return new Response(JSON.stringify(r), { headers: { "Content-Type": "application/json" } });
});
