// Renders the morning email with today's published data, without sending anything and without touching Supabase.
//   node tools/digest_preview.mjs [out-dir]   writes preview-es.html and preview-en.html (default: current folder)
import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { email, bogotaToday } from "../supabase/functions/digest/mail.js";

const RAW = "https://raw.githubusercontent.com/martinfgaleano-crypto/signalpoint";
const out = process.argv[2] || ".";
const [lb, lm] = await Promise.all([fetch(`${RAW}/drafts/live/briefs-live.json`).then((r) => r.json()), fetch(`${RAW}/data/markets-live.json`).then((r) => r.json())]);
const briefs = (lb.briefs || []).filter((b) => !(lb.retracted || []).includes(b.id));
const opts = { stats: lm.stats || {}, today: process.env.DAY || bogotaToday() };
for (const lang of ["es", "en"]) {
  const m = email(lang, [], briefs, lm.markets || {}, "#unsubscribe", opts);
  writeFileSync(join(out, `preview-${lang}.html`), `<!DOCTYPE html><meta charset="utf-8"><title>${m.subject.replace(/</g, "&lt;")}</title><p style="font:13px sans-serif;color:#777;max-width:560px;margin:12px auto">Asunto: <b>${m.subject.replace(/</g, "&lt;")}</b></p>${m.html}`);
  console.log(lang, "·", m.subject);
}
