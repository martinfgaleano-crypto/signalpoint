// The loop that emails the readers, kept apart from Supabase and Resend so tools/digest_selftest.mjs can check it.
// It returns counts only: never an address or an id (the GitHub log is public).
const MAX = 90;   // Resend's free plan allows 100 emails a day; the rest is left for the founder's test and sign-in codes
export async function sendAll(subs, io, { max = MAX, pause = 150 } = {}) {
  const r = { sent: 0, failed: 0, skipped: 0, left: 0 };
  if (!io.ready) return { ...r, left: subs.length, sender_ready: false };
  for (let i = 0; i < subs.length; i++) {
    const s = subs[i];
    if (r.sent >= max) { r.left = subs.length - i; break; }
    const to = await io.address(s.user_id);
    if (!to || !(await io.claim(s.user_id))) { r.skipped++; continue; }
    let status = 0;
    try { status = await io.send(s, to); } catch { /* a network error counts as a failed send */ }
    if (status >= 200 && status < 300) r.sent++;
    else {
      r.failed++;
      await io.release(s.user_id, s.last_sent ?? null);   // so a later run this morning can try again
      if (status === 429 || status === 401 || status === 403) { r.left = subs.length - i - 1; break; }   // quota or key: stop, the rest would fail too
    }
    if (pause) await new Promise((ok) => setTimeout(ok, pause));   // Resend allows 10 requests a second
  }
  return r;
}
