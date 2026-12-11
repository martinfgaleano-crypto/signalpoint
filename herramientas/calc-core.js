/* SignalPoint calculators: pure math (no page, no network).
   Used by deuda-tarjeta.html, hipoteca-baja-tasa.html, dolares-a-pesos.html and tu-cuota-y-las-tasas.html,
   and by tools/calc_selftest.cjs. Plain arithmetic only: no forecasts, no advice. */
(function (root) {
  "use strict";

  /* Effective annual rate (0.24 = 24% EA) -> equivalent monthly rate. */
  function eaToMonthly(ea) { return Math.pow(1 + ea, 1 / 12) - 1; }
  function monthlyToEa(m) { return Math.pow(1 + m, 12) - 1; }

  /* Fixed monthly payment that pays off `principal` in `n` months at monthly rate `m`. */
  function annuity(principal, m, n) {
    if (!(n > 0)) return NaN;
    if (m === 0) return principal / n;
    return principal * m / (1 - Math.pow(1 + m, -n));
  }

  /* One debt, one fixed payment each month. Interest is added, then the payment is taken.
     Returns {months, interest, total, never, minToCover}. never = payment does not cover the interest. */
  function payoff(balance, m, payment, cap) {
    cap = cap || 1200;
    var b = balance, months = 0, interest = 0, total = 0;
    var minToCover = balance * m;
    if (!(balance > 0)) return { months: 0, interest: 0, total: 0, never: false, minToCover: 0 };
    if (!(payment > minToCover)) return { months: Infinity, interest: Infinity, total: Infinity, never: true, minToCover: minToCover };
    while (b > 0.005 && months < cap) {
      var i = b * m;
      interest += i; b += i;
      var p = Math.min(payment, b);
      b -= p; total += p; months++;
    }
    if (b > 0.005) return { months: Infinity, interest: Infinity, total: Infinity, never: true, minToCover: minToCover };
    return { months: months, interest: interest, total: total, never: false, minToCover: minToCover };
  }

  /* Several debts, one monthly budget. Every month: interest on each, the minimum on each,
     and whatever is left goes to the debt with the highest rate still open ("avalanche").
     debts: [{name, balance, m, min}]. Returns {order, months, interest, short, never}. */
  function avalanche(debts, budget, cap) {
    cap = cap || 1200;
    var ds = debts.filter(function (d) { return d.balance > 0; }).map(function (d, k) {
      return { name: d.name, b: d.balance, m: d.m, min: d.min || 0, k: k, paidOff: 0 };
    });
    var order = ds.slice().sort(function (a, b) { return b.m - a.m || a.k - b.k; });
    var sumMin = ds.reduce(function (s, d) { return s + d.min; }, 0);
    if (!ds.length) return { order: [], months: 0, interest: 0, short: 0, never: false };
    if (budget < sumMin) return { order: order, months: Infinity, interest: Infinity, short: sumMin - budget, never: true };
    var months = 0, interest = 0;
    function open() { return ds.some(function (d) { return d.b > 0.005; }); }
    while (open() && months < cap) {
      months++;
      var left = budget;
      ds.forEach(function (d) { if (d.b > 0.005) { var i = d.b * d.m; interest += i; d.b += i; } });
      ds.forEach(function (d) { if (d.b > 0.005) { var p = Math.min(d.min, d.b, left); d.b -= p; left -= p; } });
      for (var j = 0; j < order.length && left > 0.005; j++) {
        var d = order[j];
        if (d.b > 0.005) { var p2 = Math.min(d.b, left); d.b -= p2; left -= p2; }
      }
      ds.forEach(function (d) { if (d.b <= 0.005 && !d.paidOff) d.paidOff = months; });
    }
    if (open()) return { order: order, months: Infinity, interest: Infinity, short: 0, never: true };
    return { order: order, months: months, interest: interest, short: 0, never: false };
  }

  /* Mortgage: same balance and months left, two rates (EA). */
  function refinance(balance, eaNow, eaNew, n) {
    var q1 = annuity(balance, eaToMonthly(eaNow), n), q2 = annuity(balance, eaToMonthly(eaNew), n);
    return { now: q1, next: q2, monthly: q1 - q2, total: (q1 - q2) * n, totalNow: q1 * n, totalNew: q2 * n };
  }

  /* UVR loan (constant payment in UVR) against a fixed-rate loan in pesos, same balance and months.
     realEa: the loan's rate over the UVR (0.075 = UVR + 7.5%); infl: yearly inflation the user picks (the UVR follows it);
     fixedEa: the fixed peso rate offered. Payment in pesos in month k = payment today * (1+infl)^(k/12).
     equivEa: the peso rate the UVR loan costs at that inflation; breakEven: the inflation at which both cost the same. */
  function uvrVsFixed(balance, realEa, infl, fixedEa, n) {
    var q = annuity(balance, eaToMonthly(realEa), n), g = Math.pow(1 + infl, 1 / 12);
    var total = g === 1 ? q * n : q * g * (Math.pow(g, n) - 1) / (g - 1);
    var f = annuity(balance, eaToMonthly(fixedEa), n);
    return { uvrFirst: q * g, uvrYear: q * Math.pow(g, 12), uvrLast: q * Math.pow(g, n), uvrTotal: total,
             fixed: f, fixedTotal: f * n, equivEa: (1 + realEa) * (1 + infl) - 1, breakEven: (1 + fixedEa) / (1 + realEa) - 1 };
  }

  /* "Tu cuota y las tasas": one variable-rate loan, same balance and months left, the rate moved by each step.
     rate: yearly rate as a fraction (0.24); kind "ea" = effective annual (Colombia), "apr" = APR, monthly rate = APR/12 (US).
     steps: rate changes in points (-1, 0.25...). A step that would take the rate below zero is left out.
     Returns {now, rows:[{step, rate, pay, monthly, total}]}; monthly and total are new minus today (positive = you pay more). */
  function monthlyRate(rate, kind) { return kind === "apr" ? rate / 12 : eaToMonthly(rate); }
  function rateSteps(balance, rate, n, kind, steps) {
    var now = annuity(balance, monthlyRate(rate, kind), n), rows = [];
    (steps || [-1, -0.5, -0.25, 0.25, 0.5, 1]).forEach(function (d) {
      var r = rate + d / 100;
      if (r < -1e-12) return;
      r = Math.max(0, r);
      var q = annuity(balance, monthlyRate(r, kind), n);
      rows.push({ step: d, rate: r, pay: q, monthly: q - now, total: (q - now) * n });
    });
    return { now: now, totalNow: now * n, rows: rows };
  }

  /* Dollars to pesos through a service.
     usd: amount sent; trm: official rate; pct: % fee (0.01 = 1%); fixed: fixed fee in USD;
     spread: how far below the TRM the service's rate is (0.02 = 2%). */
  function remit(usd, trm, pct, fixed, spread) {
    var feeUsd = usd * pct + fixed;
    var netUsd = Math.max(0, usd - feeUsd);
    var rate = trm * (1 - spread);
    var received = netUsd * rate;
    var ideal = usd * trm;
    var feeCop = Math.min(feeUsd, usd) * trm;
    var spreadCop = netUsd * trm * spread;
    var lost = ideal - received;
    return { ideal: ideal, received: received, lost: lost, feeCop: feeCop, spreadCop: spreadCop,
             rate: rate, netUsd: netUsd, lostShare: ideal > 0 ? lost / ideal : 0 };
  }

  /* Reads "1.234.567", "1,234,567", "2,5", "2.5" in either language.
     Both separators: the last one is the decimal mark. One separator: thousands if it repeats
     or is followed by exactly three digits at the end, decimal otherwise. */
  function parseNum(s) {
    s = String(s == null ? "" : s).replace(/[\s$%]|COP|USD/gi, "");
    if (!s) return NaN;
    var hasDot = s.indexOf(".") >= 0, hasCom = s.indexOf(",") >= 0;
    if (hasDot && hasCom) {
      var dec = s.lastIndexOf(".") > s.lastIndexOf(",") ? "." : ",";
      var th = dec === "." ? "," : ".";
      s = s.split(th).join("").replace(dec, ".");
    } else if (hasDot || hasCom) {
      var sep = hasDot ? "." : ",";
      var parts = s.split(sep);
      if (parts.length > 2 || /^\d{3}$/.test(parts[parts.length - 1]) && parts[0] !== "0" && parts[0] !== "") s = parts.join("");
      else s = parts.join(".");
    }
    var x = parseFloat(s);
    return isNaN(x) ? NaN : x;
  }

  var api = { eaToMonthly: eaToMonthly, monthlyToEa: monthlyToEa, annuity: annuity, payoff: payoff,
              avalanche: avalanche, refinance: refinance, monthlyRate: monthlyRate, rateSteps: rateSteps, uvrVsFixed: uvrVsFixed, remit: remit, parseNum: parseNum };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.SPCalc = api;
})(this);
