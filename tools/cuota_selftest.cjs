// Self-test for "Tu cuota y las tasas" (SPCalc.rateSteps in herramientas/calc-core.js). Run: node tools/cuota_selftest.cjs
// Expected values were worked out separately with Python's Decimal (40 digits), not with the code under test:
//   EA -> monthly m = (1+ea)^(1/12) - 1; APR -> monthly m = APR/12; payment q = P*m / (1 - (1+m)^-n).
// Check by hand: at 24% EA, (1+m)^36 = 1.24^3 = 1.906624, so q = 10,000,000 * m * 1.906624 / 0.906624.
// US textbook values: 20,000 at 7% APR over 60 months = 396.02; 200,000 at 6% APR over 360 months = 1,199.10.
const C = require("../herramientas/calc-core.js");
let fail = 0;
function near(name, got, want, tol) {
  const ok = Math.abs(got - want) <= (tol == null ? 0.01 : tol);
  if (!ok) fail++;
  console.log((ok ? "ok   " : "FAIL ") + name + ": got " + got + ", want " + want);
}
function eq(name, got, want) { const ok = got === want; if (!ok) fail++; console.log((ok ? "ok   " : "FAIL ") + name + ": got " + got + ", want " + want); }

// 1. Colombia: 10,000,000 at 24% EA, 36 months left
near("CO monthly rate", C.monthlyRate(0.24, "ea"), 0.0180875824835107, 1e-12);
const co = C.rateSteps(10e6, 0.24, 36, "ea");
near("CO payment today", co.now, 380380.6083342274);
near("CO total today", co.totalNow, 380380.6083342274 * 36, 0.5);
eq("CO six rows", co.rows.length, 6);
const by = (x, d) => x.rows.filter((w) => w.step === d)[0];
near("CO -1 point (23% EA)", by(co, -1).pay, 376140.0103160429);
near("CO +1 point (25% EA)", by(co, 1).pay, 384616.0885554514);
near("CO +0.25 point (24.25% EA)", by(co, 0.25).pay, 381439.9661599858);
near("CO +0.25 difference a month", by(co, 0.25).monthly, 381439.9661599858 - 380380.6083342274);
near("CO +0.25 difference over 36 months", by(co, 0.25).total, (381439.9661599858 - 380380.6083342274) * 36, 0.05);
near("CO -1 difference a month is negative", by(co, -1).monthly, 376140.0103160429 - 380380.6083342274);
eq("CO steps in order", co.rows.map((w) => w.step).join(","), "-1,-0.5,-0.25,0.25,0.5,1");
let up = true; for (let i = 1; i < co.rows.length; i++) if (!(co.rows[i].pay > co.rows[i - 1].pay)) up = false;
eq("CO payment grows with the rate", up, true);

// 2. United States: APR / 12
const us = C.rateSteps(20000, 0.07, 60, "apr");
near("US 20,000 at 7% APR, 60 months", us.now, 396.0239708069907);
near("US +0.25 point (7.25% APR)", by(us, 0.25).pay, 398.3872270536547);
near("US 200,000 at 6% APR, 360 months", C.rateSteps(200000, 0.06, 360, "apr").now, 1199.1010503055048);

// 3. Edges: a rate that would go below zero is left out; zero rate = balance / months
const low = C.rateSteps(1200, 0.003, 12, "apr");
eq("negative rates left out", low.rows.map((w) => w.step).join(","), "-0.25,0.25,0.5,1");
near("0.30% - 0.25 = 0.05% APR", by(low, -0.25).rate, 0.0005, 1e-12);
near("zero rate payment", C.rateSteps(1200, 0, 12, "apr").now, 100, 1e-9);

console.log(fail ? fail + " FAILED" : "all passed");
process.exit(fail ? 1 : 0);
