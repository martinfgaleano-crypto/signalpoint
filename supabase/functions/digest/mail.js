// The morning email (plan of 16 Dec 2026, step 1): "your morning in one minute".
// 1. The dollar (Colombia) or the Fed's rate (US), with what it means. 2. What touches you today: the arrows and colours
// of the story of the day, from the same rules as the site (meaning.js). 3. The next rate decision, from the official
// calendars the stories cite. 4. The story of the day and two more headlines. 5. The markets the reader follows.
// Plain JavaScript so Deno (the function) and Node (tools/digest_preview.mjs) can both use it. No model calls.
import { makeMeaning } from "./meaning.js";

const SITE = "https://signalpointnews.com/";
const M = makeMeaning();
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const NAMES = { usdcop: ["Dollar in pesos (TRM)", "Dólar en pesos (TRM)"], colcap: ["Colombian stocks (MSCI Colcap)", "Acciones colombianas (MSCI Colcap)"], sp500: ["S&P 500", "S&P 500"], nasdaq: ["Nasdaq", "Nasdaq"], dow: ["Dow Jones", "Dow Jones"], us10y: ["10-year Treasury yield", "Bono del Tesoro a 10 años"], brent: ["Brent oil", "Petróleo Brent"], btc: ["Bitcoin", "Bitcoin"], eurusd: ["Euro in dollars", "Euro en dólares"], gold: ["Gold", "Oro"] };
const C = { good: "#0E7A37", bad: "#B42318", eq: "#6B7280", ink: "#111", soft: "#444", mute: "#777", line: "#E6E8EE", blue: "#2F5BFF" };

// Today's date in Bogotá (the email goes out at 7:00 there; New York is on the same clock in winter).
export function bogotaToday(now = new Date()) { return new Date(now.getTime() - 5 * 3600e3).toISOString().slice(0, 10); }
const dayName = (iso, en, withWeekday) => new Date(iso + "T12:00:00Z").toLocaleDateString(en ? "en-US" : "es-CO", { ...(withWeekday ? { weekday: "long" } : {}), day: "numeric", month: "long", timeZone: "UTC" });
const num = (v, en, d = 2) => v.toLocaleString(en ? "en-US" : "es-CO", { minimumFractionDigits: d, maximumFractionDigits: d });
const pct = (v, en) => (v >= 0 ? "+" : "−") + Math.abs(v).toFixed(2).replace(".", en ? "." : ",") + " %";

function regionOf(b) { const r = String(b.region || "").toLowerCase(); return { co: r.includes("colombia"), us: /^us|united states|ee\. ?uu/.test(r) }; }

// The previous morning email: 6:55 in Bogotá (11:55 UTC) on the weekday before.
export function previousSend(today) {
  const d = new Date(today + "T11:55:00Z");
  do d.setUTCDate(d.getUTCDate() - 1); while (d.getUTCDay() === 0 || d.getUTCDay() === 6);
  return d.toISOString();
}
// Only stories published after the previous morning email, so nobody gets the same one twice (24 Dec 2026: the same story
// led on 18, 22 and 23 Dec). "published" is written by the robot (briefs-live.json); without it, the event's own date.
export function freshOnly(briefs, published, today) {
  const since = previousSend(today), p = published || {};
  return briefs.filter((b) => (p[b.id] ? Date.parse(p[b.id]) > Date.parse(since) : b.eventDate > since.slice(0, 10)));
}

// The story of the day for the reader's country: the newest one about that country (the list comes newest first).
// A Colombian story only goes to an account set to Colombia (Martin, 16 Dec 2026): everyone else gets the US or world one.
export function storyOfDay(briefs, cc) {
  const open = briefs.filter((b) => !b.private && (cc === "co" || !(regionOf(b).co && !regionOf(b).us)));
  const mine = open.filter((b) => regionOf(b)[cc]);
  const pool = mine.length ? mine : open;
  const top = pool.reduce((d, b) => (b.eventDate > d ? b.eventDate : d), "");
  return pool.filter((b) => b.eventDate === top)[0] || pool[0] || null;
}

// The official dollar (TRM). Its series can already hold tomorrow's value, set the afternoon before.
export function trm(markets, today) {
  const s = (markets.usdcop && markets.usdcop.series) || [];
  const past = s.filter((p) => p[0] <= today), next = s.filter((p) => p[0] > today)[0];
  const now = past[past.length - 1], prev = past[past.length - 2];
  if (!now) return null;
  return { date: now[0], v: now[1], prev: prev ? prev[1] : null, next: next ? { date: next[0], v: next[1] } : null };
}

// The next rate decision, taken from the dates the stories cite from the central banks' own calendars.
export function nextDecision(briefs, cc, today) {
  const rx = cc === "co" ? /banco de la rep[uú]blica|banrep/i : /\bfed\b|federal reserve|fomc/i;
  let best = null;
  for (const b of briefs) for (const w of b.watch || []) {
    if (!w || !w.due || w.due <= today || w.status === "resolved") continue;
    if (!rx.test(w.text || "") || !/\brate\b|tasa/i.test(w.text || "")) continue;
    if (!/calendar|calendario|schedul|meeting|reuni/i.test((w.note || "") + " " + (w.text || ""))) continue;
    if (!best || w.due < best) best = w.due;
  }
  return best;
}

function dot(a, g) { const col = a === 2 || (a === 0 && !g) ? C.eq : g > 0 ? C.good : g < 0 ? C.bad : C.eq; const sym = a === 2 ? "↕" : a > 0 ? "▲" : a < 0 ? "▼" : "="; return `<span style="display:inline-block;width:22px;height:22px;line-height:22px;border-radius:50%;background:${col};color:#fff;font-size:11px;text-align:center;font-weight:700">${sym}</span>`; }

function marketLine(id, m, en) {
  const s = m.series || []; if (s.length < 2) return "";
  const a = s[s.length - 2][1], b = s[s.length - 1][1], ch = (b / a - 1) * 100;
  const n = (en ? m.name : m.es && m.es.name) || (NAMES[id] || [m.name || id, m.name || id])[en ? 0 : 1];   // the data's own name first: Colcap is an ETF price in pesos, not the index level
  return `<tr><td style="padding:5px 0;color:${C.soft}">${esc(n)}</td><td style="padding:5px 0;text-align:right">${esc((m.prefix || "") + num(b, en, m.decimals ?? 2))}</td><td style="padding:5px 0 5px 10px;text-align:right;color:${ch >= 0 ? C.good : C.bad}">${ch >= 0 ? "▲" : "▼"} ${pct(ch, en)}</td></tr>`;
}

// opts.country is the country saved on the reader's account: "co" gets the Colombian email (TRM, BanRep, Colombian story);
// "us", none or any other gets the US and world one (Fed rate, Fed date, a story that is not only about Colombia).
export function email(lang, watch, briefs, markets, unsub, opts = {}) {
  const en = lang === "en", cc = opts.country === "co" ? "co" : "us", today = opts.today || bogotaToday();
  const T = (e, s) => (en ? e : s), H = (t) => `<h2 style="font-size:13px;letter-spacing:.04em;text-transform:uppercase;color:${C.mute};margin:24px 0 10px">${t}</h2>`;
  const stats = opts.stats || {};
  const parts = [];
  let subject = "";

  // 1. The number of the morning.
  if (cc === "co") {
    const t = trm(markets, today);
    if (t) {
      const stale = t.date < today;
      let h = `<p style="margin:0;font-size:15px;color:${C.soft}">${stale ? T(`Official dollar (TRM) of ${dayName(t.date, en)}`, `Dólar oficial (TRM) del ${dayName(t.date, en)}`) : T("Official dollar (TRM) today", "Dólar oficial (TRM) hoy")}</p><p style="margin:2px 0 0;font-size:30px;font-weight:700">$${num(t.v, en)}</p>`;
      if (stale) h += `<p style="margin:4px 0 0;font-size:13px;color:${C.mute}">${T("Today's has not been published yet.", "La de hoy todavía no ha salido.")}</p>`;
      if (t.next) {
        const ch = (t.next.v / t.v - 1) * 100, diff = Math.round(Math.abs(t.next.v - t.v)) * 1000;
        h += `<p style="margin:8px 0 0;font-size:16px">${T("Tomorrow, already set: ", "Mañana, ya fijada: ")}<b>$${num(t.next.v, en)}</b> <span style="color:${C.mute}">(${pct(ch, en)})</span></p>`;
        if (Math.abs(ch) >= 0.1) h += `<p style="margin:6px 0 0;font-size:14px;color:${C.soft};line-height:1.5">${ch < 0 ? T(`If you are paid in dollars, you get about ${num(diff, en, 0)} pesos less per 1,000 dollars tomorrow; if you pay in dollars, it costs you that much less.`, `Si te pagan en dólares, mañana recibes unos ${num(diff, en, 0)} pesos menos por cada 1.000 dólares; si pagas en dólares, te cuesta eso menos.`) : T(`If you pay in dollars, it costs about ${num(diff, en, 0)} pesos more per 1,000 dollars tomorrow; if you are paid in dollars, you get that much more.`, `Si pagas en dólares, mañana te cuesta unos ${num(diff, en, 0)} pesos más por cada 1.000 dólares; si te pagan en dólares, recibes eso más.`)}</p>`;
        else h += `<p style="margin:6px 0 0;font-size:14px;color:${C.soft}">${T("Almost the same: what you pay or get in dollars is worth about the same in pesos.", "Casi igual: lo que pagas o recibes en dólares vale más o menos lo mismo en pesos.")}</p>`;
        subject = T(`Dollar tomorrow: ${num(t.next.v, en)} (${pct(ch, en)}) · what touches you today`, `Dólar mañana: ${num(t.next.v, en)} (${pct(ch, en)}) · lo que te toca hoy`);
      } else if (t.prev) {
        const ch = (t.v / t.prev - 1) * 100;
        h += `<p style="margin:6px 0 0;font-size:14px;color:${C.mute}">${pct(ch, en)} ${T("against the day before", "frente al día anterior")}</p>`;
        subject = T(`Dollar today: ${num(t.v, en)} (${pct(ch, en)}) · what touches you today`, `Dólar hoy: ${num(t.v, en)} (${pct(ch, en)}) · lo que te toca hoy`);
      }
      parts.push(h);
    }
  } else if (stats.fed && stats.fed.valueText) {
    const f = stats.fed, moved = f.move === "up" || f.move === "down";
    parts.push(`<p style="margin:0;font-size:15px;color:${C.soft}">${T("The Fed's interest rate", "La tasa de interés de la Fed")}</p><p style="margin:2px 0 0;font-size:30px;font-weight:700">${esc(en ? f.valueText : (f.es && f.es.valueText) || f.valueText)}</p><p style="margin:6px 0 0;font-size:14px;color:${C.soft}">${moved ? (f.move === "up" ? T("Raised", "Subió") : T("Cut", "Bajó")) + T(" on ", " el ") + dayName(f.asOf, en) + (f.prevText ? T(" (was ", " (antes ") + esc(en ? f.prevText : (f.es && f.es.prevText) || f.prevText) + ")" : "") : T("In effect since ", "Vigente desde el ") + dayName(f.asOf, en)}. ${T("Card and variable-rate loans move with it.", "Las tarjetas y los préstamos de tasa variable se mueven con ella.")}</p>`);
  }

  // 2. What touches you today: the arrows of the story of the day, exactly as the site shows them.
  const fresh = freshOnly(briefs, opts.published, today);
  const st = storyOfDay(fresh, cc);
  if (st) {
    const rows = M.rows(st, lang, cc).filter((r) => r && r[1]).slice(0, 3);
    if (rows.length) parts.push(H(T("What touches you today", "Lo que te toca hoy")) + `<table style="width:100%;border-collapse:collapse;font-size:15px">${rows.map((r) => `<tr><td style="padding:6px 10px 6px 0;width:22px;vertical-align:top">${dot(r[0], r[3])}</td><td style="padding:6px 0;vertical-align:top"><b>${esc(r[1])}</b><br><span style="color:${C.soft};font-size:13.5px">${esc(M.words(r[0], r[3], lang))}</span></td></tr>`).join("")}</table><p style="margin:6px 0 0;font-size:12.5px;color:${C.mute}">${T("From the story of the day, below. This is how it tends to work; not a forecast or a recommendation.", "Según la noticia del día, abajo. Así suele funcionar; no es un pronóstico ni una recomendación.")}</p>`);
  }

  // 3. The next rate decision.
  const nd = nextDecision(briefs, cc, today);
  if (nd) parts.push(H(T("Next date", "Próxima fecha")) + `<p style="margin:0;font-size:15px">${cc === "co" ? T("Banco de la República decides its rate on ", "El Banco de la República decide su tasa el ") : T("The Fed decides its rate on ", "La Fed decide su tasa el ")}<b>${dayName(nd, en, true)}</b>.</p>`);

  // 4. The story of the day and two more headlines.
  const title = (b) => (en ? b.title : (b.es && b.es.title) || b.title), summary = (b) => (en ? b.summary : (b.es && b.es.summary) || b.summary) || "";
  if (st) {
    const first = summary(st).split(/(?<=\.)\s/)[0];
    parts.push(H(T("The story of the day", "La noticia del día")) + `<a href="${SITE}#briefing" style="color:${C.ink};font-weight:700;font-size:17px;line-height:1.35;text-decoration:none">${esc(title(st))}</a><p style="margin:6px 0 0;color:${C.soft};font-size:14.5px;line-height:1.5">${esc(first)}</p><p style="margin:4px 0 0;color:${C.mute};font-size:12.5px">${T("Source: ", "Fuente: ")}${esc((st.source && st.source.name) || "")} · ${dayName(st.eventDate, en)}</p>`);
    if (!subject) subject = T("Your morning: ", "Tu mañana: ") + title(st);
  } else {
    parts.push(H(T("The story of the day", "La noticia del día")) + `<p style="margin:0;font-size:15px;line-height:1.5;color:${C.soft}">${T("No new story since the last email. We would rather say so than send you the same one again.", "No hay una noticia nueva desde el último correo. Preferimos decirlo a mandarte la misma otra vez.")}</p>`);
    if (!subject) subject = T("Your morning: no new story; this is how the markets closed", "Tu mañana: sin noticias nuevas; así cerraron los mercados");
  }
  const more = fresh.filter((b) => !b.private && b !== st && (cc === "co" || !(regionOf(b).co && !regionOf(b).us))).slice(0, 2);
  if (more.length) parts.push(`<ul style="margin:16px 0 0;padding-left:18px;font-size:14.5px;line-height:1.45">${more.map((b) => `<li style="margin:0 0 6px"><a href="${SITE}#briefing" style="color:${C.ink};text-decoration:none">${esc(title(b))}</a></li>`).join("")}</ul>`);

  // 5. The markets the reader follows.
  const ids = (watch && watch.length ? watch : cc === "co" ? ["colcap", "sp500", "brent"] : ["sp500", "nasdaq", "us10y"]).filter((i) => markets[i] && !(cc === "co" && i === "usdcop")).slice(0, 5);
  if (ids.length) parts.push(H(T("Your markets, last close", "Tus mercados, último cierre")) + `<table style="width:100%;border-collapse:collapse;font-size:14px">${ids.map((i) => marketLine(i, markets[i], en)).join("")}</table>`);

  if (!subject) subject = T("Your morning in one minute", "Tu mañana en un minuto");
  const html = `<div style="font-family:-apple-system,Segoe UI,Inter,Arial,sans-serif;max-width:560px;margin:0 auto;padding:24px 20px;color:${C.ink}">
<p style="margin:0 0 2px;font-weight:700">SignalPoint</p><h1 style="font-size:22px;margin:0 0 2px">${T("Your morning in one minute", "Tu mañana en un minuto")}</h1><p style="margin:0 0 18px;color:${C.mute};font-size:13px">${dayName(today, en, true)}</p>
${parts.join("\n")}
<p style="margin:26px 0"><a href="${SITE}" style="background:${C.blue};color:#fff;padding:12px 18px;border-radius:999px;text-decoration:none;font-weight:600">${T("Open SignalPoint", "Abrir SignalPoint")}</a></p>
<p style="color:${C.mute};font-size:12px;line-height:1.5;border-top:1px solid ${C.line};padding-top:12px">${T("Last closes and official figures with their date, not real time. Written with AI from cited sources; not investment advice. You get this because you turned on the morning summary.", "Últimos cierres y cifras oficiales con su fecha, no tiempo real. Escrito con IA a partir de fuentes citadas; no es asesoría de inversión. Lo recibes porque activaste el resumen de la mañana.")} <a href="${esc(unsub)}" style="color:${C.mute}">${T("Unsubscribe", "Darme de baja")}</a></p></div>`;
  return { subject, html };
}
