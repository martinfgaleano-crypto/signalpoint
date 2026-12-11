// Pure logic of the dollar alert (no network). Used by index.ts and by tools/alerts_selftest.mjs.
// The reader's number is stored on their waitlist row as "fx:up:4200" or "fx:down:3800" inside `source`
// (see index.html, waitBlock). "fx:off" means they stopped it.
export function parseFx(source) {
  const m = /\bfx:(up|down):(\d+(?:\.\d+)?)\b/.exec(String(source ?? ""));
  if (!m) return null;
  const n = Number(m[2]);
  return n >= 1000 && n <= 20000 ? { dir: m[1], n } : null;
}
// An alert fires once, on the day the TRM crosses the number: yesterday on one side, today on or past it.
export function crossed(a, prev, cur) {
  if (!a || !(prev > 0) || !(cur > 0)) return false;
  return a.dir === "up" ? prev < a.n && cur >= a.n : prev > a.n && cur <= a.n;
}
// The last two points of a [[date, value], ...] series, or null.
export function lastTwo(series) {
  const s = (series ?? []).filter((p) => Array.isArray(p) && p[1] > 0);
  return s.length < 2 ? null : { prev: s[s.length - 2], cur: s[s.length - 1] };
}
// One alert per email: the newest row wins (rows come oldest first).
export function latestByEmail(rows) {
  const by = new Map();
  for (const r of rows ?? []) if (r && r.email) by.set(String(r.email).toLowerCase(), r);
  return [...by.values()];
}
export function stopSource(source) {
  return String(source ?? "").replace(/\bfx:(up|down):\d+(?:\.\d+)?\b/, "fx:off");
}
