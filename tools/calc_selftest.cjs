// Self-test for herramientas/calc-core.js. Run: node tools/calc_selftest.cjs
// Expected values come from closed-form formulas worked out separately (not from the code under test):
//   months n = ceil(-ln(1 - B*m/q) / ln(1+m)); last payment from the balance after n-1 payments;
//   annuity q = P*m / (1 - (1+m)^-n); remittance by hand.
const C = require("../herramientas/calc-core.js");
let fail = 0;
function near(name, got, want, tol) {
  const ok = Math.abs(got - want) <= (tol == null ? 1 : tol);
  if (!ok) fail++;
  console.log((ok ? "ok   " : "FAIL ") + name + ": got " + got + ", want " + want);
}
function eq(name, got, want) { const ok = got === want; if (!ok) fail++; console.log((ok ? "ok   " : "FAIL ") + name + ": got " + got + ", want " + want); }

// 1. Card debt: 5,000,000 at 2% monthly, paying 300,000 -> 21 months, interest 1,143,337
let a = C.payoff(5e6, 0.02, 3e5);
eq("D1 months", a.months, 21); near("D1 interest", a.interest, 1143336.56);
// same debt paying 400,000 -> 15 months, interest 811,975; saves 331,362 and 6 months
let b = C.payoff(5e6, 0.02, 4e5);
eq("D2 months", b.months, 15); near("D2 interest", b.interest, 811974.93);
near("D1-D2 saved", a.interest - b.interest, 331361.64);
// 24% EA -> 1.8088% monthly; 5,000,000 paying 300,000 -> 21 months, interest 1,004,110
near("EA->monthly", C.eaToMonthly(0.24), 0.0180876, 1e-6);
let c = C.payoff(5e6, C.eaToMonthly(0.24), 3e5);
eq("D3 months", c.months, 21); near("D3 interest", c.interest, 1004110.43);
// payment equal to first-month interest never ends
eq("D4 never", C.payoff(5e6, 0.02, 1e5).never, true);

// 2. Avalanche, by hand: A 1,000 at 10%/month, B 1,000 at 0%, no minimums, 600 a month.
// M1: A 1,100 -> pay 600 -> 500. M2: A 550 paid, 50 to B -> 950. M3: B 350. M4: B 0. Interest 100+50 = 150.
let av = C.avalanche([{ name: "B", balance: 1000, m: 0, min: 0 }, { name: "A", balance: 1000, m: 0.10, min: 0 }], 600);
eq("AV first in order", av.order[0].name, "A"); eq("AV months", av.months, 4); near("AV interest", av.interest, 150, 1e-6);
let short = C.avalanche([{ name: "A", balance: 1000, m: 0.02, min: 300 }, { name: "B", balance: 1000, m: 0.01, min: 300 }], 500);
eq("AV short of minimums", short.never, true); near("AV short by", short.short, 100, 1e-9);

// 3. Mortgage: 150,000,000, 180 months, 13% EA vs 11% EA
let h = C.refinance(150e6, 0.13, 0.11, 180);
near("H now", h.now, 1827770.21); near("H new", h.next, 1656379.61); near("H monthly", h.monthly, 171390.60); near("H total", h.total, 30850307.36, 2);

// 4. Remittance: 1,000 USD, TRM 4,000, 1% + 5 USD fee, rate 2% under TRM.
// fees 15 USD -> 985 USD at 3,920 = 3,861,200; ideal 4,000,000; lost 138,800 = 60,000 fees + 78,800 rate; 3.47%
let r = C.remit(1000, 4000, 0.01, 5, 0.02);
near("R received", r.received, 3861200, 1e-6); near("R lost", r.lost, 138800, 1e-6);
near("R fees", r.feeCop, 60000, 1e-6); near("R rate", r.spreadCop, 78800, 1e-6); near("R share", r.lostShare, 0.0347, 1e-9);

// 5. Number reading in both languages
// UVR vs fixed, closed form by hand: 150,000,000 at UVR + 7.5% EA, 5% inflation, 180 months, against 12% EA fixed.
// q = B*m/(1-(1+m)^-n) with m = 1.075^(1/12)-1; g = 1.05^(1/12); total = q*g*(g^n-1)/(g-1).
let u = C.uvrVsFixed(150e6, 0.075, 0.05, 0.12, 180);
near("U1 first", u.uvrFirst, 1375204.36); near("U1 month 12", u.uvrYear, 1438105.56); near("U1 last", u.uvrLast, 2847350.63);
near("U1 total", u.uvrTotal, 364187936.72, 5); near("U1 fixed", u.fixed, 1741481.01); near("U1 fixed total", u.fixedTotal, 313466581.75, 5);
near("U1 equivalent EA", u.equivEa, 0.12875, 1e-9); near("U1 break-even inflation", u.breakEven, 0.0418605, 1e-6);
near("U2 zero inflation total", C.uvrVsFixed(150e6, 0.075, 0, 0.12, 180).uvrTotal, 1369624.34 * 180, 50);

[["5.000.000", 5e6], ["5,000,000", 5e6], ["2,5", 2.5], ["2.5", 2.5], ["3.486,37", 3486.37], ["3,486.37", 3486.37], ["1.000", 1000], ["0,5", 0.5], ["$ 300.000", 3e5], ["", NaN]]
  .forEach(([s, w]) => { const g = C.parseNum(s); const ok = Number.isNaN(w) ? Number.isNaN(g) : g === w; if (!ok) fail++; console.log((ok ? "ok   " : "FAIL ") + "parse '" + s + "' -> " + g); });

// Monthly buys by hand (calc-past.js): 100 a month. Jan buys at 10 (10 units), Feb at 5 (20 units; value 150 vs 200 put: -50),
// a second February price is skipped, Mar at 20 (5 units; 35 units). Last price 20 -> value 700, put 300, worst -50 on Feb 1.
const P = require("../herramientas/calc-past.js");
let mb = P.monthlyBuys([["2025-12-15", 1], ["2026-01-02", 10], ["2026-02-01", 5], ["2026-02-10", 8], ["2026-03-03", 20]], "2026-01-01", 100);
eq("M1 months", mb.months, 3); near("M1 put", mb.put, 300, 1e-9); near("M1 value", mb.value, 700, 1e-9); near("M1 worst", mb.worst, -50, 1e-9); eq("M1 worst date", mb.worstDate, "2026-02-01");
// times: the second series' latest value on or before each date; a date before the second series starts is dropped.
let tm = P.times([["2026-01-01", 2], ["2026-01-02", 3], ["2026-01-05", 4]], [["2026-01-02", 10], ["2026-01-04", 100]]);
eq("T1 length", tm.length, 2); near("T1 first", tm[0][1], 30, 1e-9); near("T1 second", tm[1][1], 400, 1e-9);

console.log(fail ? fail + " FAILED" : "all passed");
process.exit(fail ? 1 : 0);
