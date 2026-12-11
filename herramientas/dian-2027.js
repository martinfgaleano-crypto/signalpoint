/* DIAN deadlines for 2027 (Colombia), for the "Tus fechas" page.
   Where they come from: the permanent tax calendar of Decreto 2229 de 2023 (DUR 1625 de 2016, arts. 1.6.1.13.2.15,
   .30, .31 and .33), as published for 2027 by two independent sites that match date for date:
   actualicese.com and gerencie.com (both read on 10 Dec 2026). The DIAN had not published a 2027 calendar of its own
   when this was written, and the decree text itself was not read here, so the page says so and links to the DIAN.
   tools/dian_selftest.cjs checks that every date is a business day (Colombian holidays 2027) and that each row is in order.
   No personal data: the reader types only the last two digits of the NIT, and they stay in the browser. */
(function (root) {
  "use strict";
  /* Personal income tax (renta personas naturales, año gravable 2026): by the last TWO digits, pairs 01-02 ... 99-00. */
  var RENTA = ["08-10","08-11","08-12","08-13","08-17","08-18","08-19","08-20","08-23","08-24","08-25","08-26","08-27",
    "09-01","09-02","09-03","09-06","09-07","09-08","09-09","09-10","09-13","09-14","09-15","09-16","09-17","09-20",
    "09-21","09-22","09-23","09-24","09-27","09-28","10-01","10-04","10-05","10-06","10-07","10-08","10-11","10-12",
    "10-13","10-14","10-15","10-19","10-20","10-21","10-22","10-25","10-26"];
  /* By the last digit 1,2,...,9,0 (index 0 = digit 1, index 9 = digit 0). Each row: [due month "YYYY-MM", what it covers es, en, days]. */
  var IVA2 = [
    ["2027-03", "enero y febrero", "January and February", [9,10,11,12,15,16,17,18,19,23]],
    ["2027-05", "marzo y abril", "March and April", [12,13,14,17,18,19,20,21,24,25]],
    ["2027-07", "mayo y junio", "May and June", [13,14,15,16,19,21,22,23,26,27]],
    ["2027-09", "julio y agosto", "July and August", [9,10,13,14,15,16,17,20,21,22]],
    ["2027-11", "septiembre y octubre", "September and October", [10,11,12,16,17,18,19,22,23,24]],
    ["2028-01", "noviembre y diciembre", "November and December", [12,13,14,17,18,19,20,21,24,25]]];
  var IVA4 = [
    ["2027-05", "enero a abril", "January to April", [12,13,14,17,18,19,20,21,24,25]],
    ["2027-09", "mayo a agosto", "May to August", [9,10,13,14,15,16,17,20,21,22]],
    ["2028-01", "septiembre a diciembre", "September to December", [12,13,14,17,18,19,20,21,24,25]]];
  var RET = [
    ["2027-02", "enero", "January", [9,10,11,12,15,16,17,18,19,22]],
    ["2027-03", "febrero", "February", [9,10,11,12,15,16,17,18,19,23]],
    ["2027-04", "marzo", "March", [9,12,13,14,15,19,20,21,22,23]],
    ["2027-05", "abril", "April", [12,13,14,17,18,19,20,21,24,25]],
    ["2027-06", "mayo", "May", [10,11,14,15,16,17,18,21,22,23]],
    ["2027-07", "junio", "June", [13,14,15,16,19,21,22,23,26,27]],
    ["2027-08", "julio", "July", [10,11,12,13,17,18,19,20,23,24]],
    ["2027-09", "agosto", "August", [9,10,13,14,15,16,17,20,21,22]],
    ["2027-10", "septiembre", "September", [11,12,13,14,15,19,20,21,22,25]],
    ["2027-11", "octubre", "October", [10,11,12,16,17,18,19,22,23,24]],
    ["2027-12", "noviembre", "November", [10,13,14,15,16,17,20,21,22,23]],
    ["2028-01", "diciembre", "December", [12,13,14,17,18,19,20,21,24,25]]];
  var pad = function (n) { return (n < 10 ? "0" : "") + n; };
  /* "37" -> index of the pair (37-38 is index 18). "00" belongs to 99-00. */
  function rentaDate(two) {
    var n = parseInt(two, 10); if (!(n >= 0 && n <= 99)) return null;
    var i = n === 0 ? 49 : Math.floor((n - 1) / 2);
    return "2027-" + RENTA[i];
  }
  function rows(tab, digit) {
    var col = digit === 0 ? 9 : digit - 1;
    return tab.map(function (r) { return { date: r[0] + "-" + pad(r[3][col]), es: r[1], en: r[2] }; });
  }
  /* Every deadline for the chosen kinds, oldest first. kinds: renta, iva2, iva4, ret. */
  function deadlines(two, kinds) {
    var s = String(two == null ? "" : two).replace(/\D/g, "");
    if (!s) return [];
    var last2 = s.slice(-2), digit = +s.slice(-1), out = [];
    var K = {
      renta: { es: "Declaración de renta (persona natural)", en: "Income tax return (individual)" },
      iva2: { es: "IVA bimestral", en: "VAT, every two months" },
      iva4: { es: "IVA cuatrimestral", en: "VAT, every four months" },
      ret: { es: "Retención en la fuente", en: "Withholding tax" }
    };
    (kinds || []).forEach(function (k) {
      if (k === "renta") { if (last2.length === 2) out.push({ kind: k, date: rentaDate(last2), es: K[k].es + ", año gravable 2026", en: K[k].en + ", tax year 2026", pair: true }); return; }
      var tab = k === "iva2" ? IVA2 : k === "iva4" ? IVA4 : k === "ret" ? RET : null;
      if (!tab) return;
      rows(tab, digit).forEach(function (r) { out.push({ kind: k, date: r.date, es: K[k].es + " de " + r.es, en: K[k].en + " for " + r.en }); });
    });
    return out.sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : 0; });
  }
  var API = { RENTA: RENTA, IVA2: IVA2, IVA4: IVA4, RET: RET, rentaDate: rentaDate, deadlines: deadlines };
  if (typeof module !== "undefined" && module.exports) module.exports = API; else root.SPDian = API;
})(this);
