// Self-test for herramientas/dian-2027.js. Run: node tools/dian_selftest.cjs
// 1) Spot checks against the published 2027 tables (actualicese.com and gerencie.com, read 10 Dec 2026).
// 2) Every date is a business day (no weekend, no Colombian holiday: list below, Ley 51 de 1983, Easter 2027 = 28 Mar),
//    and each row goes forward digit by digit. The decree text itself was not read (see dian-2027.js).
const D = require("../herramientas/dian-2027.js");
let fail = 0;
const eq = (n, g, w) => { const ok = JSON.stringify(g) === JSON.stringify(w); if (!ok) fail++; console.log((ok ? "ok   " : "FAIL ") + n + ": " + JSON.stringify(g)); };
eq("renta 01", D.rentaDate("01"), "2027-08-10");
eq("renta 02", D.rentaDate("02"), "2027-08-10");
eq("renta 38", D.rentaDate("38"), "2027-09-08");
eq("renta 72", D.rentaDate("72"), "2027-10-05");
eq("renta 99", D.rentaDate("99"), "2027-10-26");
eq("renta 00", D.rentaDate("00"), "2027-10-26");
eq("renta pairs", D.RENTA.length, 50);
const HOL = new Set(["2027-01-01","2027-01-11","2027-03-22","2027-03-25","2027-03-26","2027-05-01","2027-05-10","2027-05-31",
  "2027-06-07","2027-07-05","2027-07-20","2027-08-07","2027-08-16","2027-10-18","2027-11-01","2027-11-15","2027-12-08",
  "2027-12-25","2028-01-01","2028-01-10"]);
function nthBusiness(ym, n) {
  const [y, m] = ym.split("-").map(Number); let c = 0;
  for (let d = 1; d <= 31; d++) {
    const dt = new Date(Date.UTC(y, m - 1, d)); if (dt.getUTCMonth() !== m - 1) break;
    const iso = dt.toISOString().slice(0, 10), wd = dt.getUTCDay();
    if (wd === 0 || wd === 6 || HOL.has(iso)) continue;
    if (++c === n) return d;
  }
}
for (const [name, tab] of [["IVA bimestral", D.IVA2], ["IVA cuatrimestral", D.IVA4], ["retención", D.RET]]) {
  const bad = [];
  for (const r of tab) r[3].forEach((day, i) => {
    const iso = r[0] + "-" + String(day).padStart(2, "0"), w = new Date(iso + "T12:00:00Z").getUTCDay();
    if (w === 0 || w === 6 || HOL.has(iso)) bad.push(iso + " is not a business day");
    if (i && day <= r[3][i - 1]) bad.push(iso + " not after the previous digit");
    if (i === 0 && nthBusiness(r[0], 7) > day) bad.push(iso + " before the 7th business day");
  });
  eq(name + ": business days, in order, from the 7th business day", bad, []);
}
// Renta dates are business days (never a weekend or a holiday) and never go backwards.
const rd = D.RENTA.map((x) => "2027-" + x);
eq("renta on business days", rd.filter((d) => { const w = new Date(d + "T12:00:00Z").getUTCDay(); return w === 0 || w === 6 || HOL.has(d); }), []);
eq("renta in order", rd.every((d, i) => i === 0 || d > rd[i - 1]), true);
// deadlines(): digit 7, IVA bimestral -> 6 dates; renta needs two digits.
eq("deadlines iva2 digit 7", D.deadlines("47", ["iva2"]).map((x) => x.date), ["2027-03-17","2027-05-20","2027-07-22","2027-09-17","2027-11-19","2028-01-20"]);
eq("deadlines renta one digit", D.deadlines("7", ["renta"]), []);
eq("deadlines mixed count", D.deadlines("47", ["renta", "ret", "iva4"]).length, 1 + 12 + 3);
console.log(fail ? fail + " FAILED" : "all passed"); process.exit(fail ? 1 : 0);
