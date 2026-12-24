// Checks the readers' sending loop without Supabase, Resend or any real address: node tools/digest_selftest.mjs
import assert from "node:assert/strict";
import { sendAll } from "../supabase/functions/digest/send.js";
const world = (n, o = {}) => {
  const db = Array.from({ length: n }, (_, i) => ({ user_id: "u" + i, last_sent: "2026-01-01" })), log = [];
  return { db, log, subs: db.map((x) => ({ ...x })), io: { ready: true,
    address: async (id) => (o.unconfirmed === id ? null : id + "@account.example"),
    claim: async (id) => { const x = db.find((y) => y.user_id === id); if (x.last_sent === "today") return false; x.last_sent = "today"; return true; },
    release: async (id, before) => { db.find((y) => y.user_id === id).last_sent = before; },
    send: async (s, to) => { log.push(to); if (o.throws === s.user_id) throw new Error("net"); return (o.status && o.status[s.user_id]) || 200; }, ...o.io } };
};
const opt = { pause: 0 };
let w = world(3); assert.deepEqual(await sendAll(w.subs, w.io, opt), { sent: 3, failed: 0, skipped: 0, left: 0 }); assert.equal(w.log[0], "u0@account.example");
w = world(3); const two = await Promise.all([sendAll(w.subs, w.io, opt), sendAll(w.subs, w.io, opt)]); assert.equal(two[0].sent + two[1].sent, 3); assert.equal(new Set(w.log).size, w.log.length);
w = world(3, { unconfirmed: "u1" }); assert.equal((await sendAll(w.subs, w.io, opt)).skipped, 1); assert.ok(!w.log.some((x) => x.startsWith("u1@")));
w = world(3, { status: { u1: 500 } }); assert.deepEqual(await sendAll(w.subs, w.io, opt), { sent: 2, failed: 1, skipped: 0, left: 0 }); assert.equal(w.db[1].last_sent, "2026-01-01");
w = world(3, { throws: "u0" }); assert.deepEqual(await sendAll(w.subs, w.io, opt), { sent: 2, failed: 1, skipped: 0, left: 0 });
w = world(5, { status: { u1: 429 } }); assert.deepEqual(await sendAll(w.subs, w.io, opt), { sent: 1, failed: 1, skipped: 0, left: 3 });
w = world(120); assert.deepEqual(await sendAll(w.subs, w.io, opt), { sent: 90, failed: 0, skipped: 0, left: 30 });
w = world(2, { io: { ready: false } }); assert.equal((await sendAll(w.subs, w.io, opt)).left, 2); assert.equal(w.log.length, 0);
console.log("digest selftest: ok");
