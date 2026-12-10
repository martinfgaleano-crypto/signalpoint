/* "Same amount every month, in the past" page. Math lives in calc-past.js (SPPast).
   Data: the site's data branch, refreshed by the nightly job (tools/fetch_history.py):
   yahoo_ICOLCAP.CL.json (iShares MSCI COLCAP on the BVC, adjusted close with dividends, via Yahoo Finance),
   fred_SP500.csv (S&P 500 via FRED, no dividends) and trm.csv (TRM, Superintendencia Financiera via datos.gov.co). */
(function () {
  "use strict";
  var L = UI.L, BASE = "https://raw.githubusercontent.com/martinfgaleano-crypto/signalpoint/data/";
  var data = null, failed = false;
  function iso(t, off) { return new Date((t + (off || 0)) * 1000).toISOString().slice(0, 10); }
  function txt(f) { return fetch(BASE + f, { cache: "no-store" }).then(function (r) { if (!r.ok) throw 0; return r.text(); }); }
  function colcap(s) {
    var r = JSON.parse(s).chart.result[0], t = r.timestamp, a = r.indicators.adjclose[0].adjclose, out = [];
    for (var i = 0; i < t.length; i++) if (a[i] > 0) out.push([iso(t[i], r.meta.gmtoffset), a[i]]);
    return out;
  }
  function csv(s, vi, di) {
    var out = [];
    s.split("\n").slice(1).forEach(function (line) {
      var c = line.replace(/"/g, "").split(","), v = parseFloat(c[vi]), d = (c[di] || "").slice(0, 10);
      if (v > 0 && /^\d{4}-\d{2}-\d{2}$/.test(d)) out.push([d, v]);
    });
    return out.sort(function (x, y) { return x[0] < y[0] ? -1 : 1; });
  }
  if (/^https?:/.test(location.protocol) && typeof fetch === "function") {
    Promise.all([txt("yahoo_ICOLCAP.CL.json"), txt("fred_SP500.csv"), txt("trm.csv")]).then(function (x) {
      var trm = csv(x[2], 0, 2);
      data = { co: colcap(x[0]), sp: SPPast.times(csv(x[1], 1, 0), trm) };
      UI.run();
    }).catch(function () { failed = true; UI.run(); });
  } else failed = true;

  function card(label, value, cls) { return '<div class="card' + (cls ? " " + cls : "") + '"><small>' + label + "</small><b>" + value + "</b></div>"; }
  function block(name, r, yrs) {
    var up = r.gain >= 0;
    return "<h2>" + name + "</h2>" + '<div class="res">' +
      card(L("Lo que pusiste en " + r.months + " meses", "What you put in over " + r.months + " months"), UI.cop(r.put)) +
      card(L("Lo que tendrías el ", "What you would have on ") + UI.date(r.lastDate), UI.cop(r.value), up ? "good" : "bad") +
      card((up ? L("Ganancia", "Gain") : L("Pérdida", "Loss")) + " (" + (up ? "+" : "−") + UI.pct(Math.abs(r.put ? r.gain / r.put : 0), 1) + ")", (up ? "+" : "−") + UI.cop(Math.abs(r.gain)), up ? "good" : "bad") +
      card(L("El peor mes del camino", "The worst month along the way"), r.worst < 0 ? "−" + UI.cop(-r.worst) : L("nunca estuvo por debajo", "never below"), r.worst < 0 ? "bad" : "") +
      "</div>" + (r.worst < 0 ? '<p class="src">' + L("El " + UI.date(r.worstDate) + " valía " + UI.cop(-r.worst) + " menos de lo que habías puesto. Si hubieras vendido ese día, habrías perdido esa plata.", "On " + UI.date(r.worstDate) + " it was worth " + UI.cop(-r.worst) + " less than you had put in. Selling that day would have locked in that loss.") + "</p>" : "");
  }
  window.CALC_RUN = function () {
    var out = document.getElementById("out"), A = UI.num("A"), y = +(UI.seg("y") || 5);
    if (failed) { out.innerHTML = '<p class="warn">' + L("No pudimos cargar los datos. Intenta de nuevo más tarde.", "We could not load the data. Try again later.") + "</p>"; return; }
    if (!data) return;
    if (!(A > 0)) { out.innerHTML = '<p class="warn">' + L("Escribe cuánto pondrías cada mes.", "Type how much you would put in each month.") + "</p>"; return; }
    var end = data.co[data.co.length - 1][0], sd = new Date(Date.UTC(+end.slice(0, 4) - y, +end.slice(5, 7), 1)), st = sd.toISOString().slice(0, 10); /* y*12 monthly buys, the last one this month */
    out.innerHTML = block(L("Fondo que copia el Colcap (iCOLCAP)", "Fund that copies the Colcap (iCOLCAP)"), SPPast.monthlyBuys(data.co, st, A)) +
      block(L("S&P 500 en pesos", "S&P 500 in pesos"), SPPast.monthlyBuys(data.sp, st, A));
    document.getElementById("srcs").innerHTML = L("Fuentes: ", "Sources: ") +
      '<a href="https://finance.yahoo.com/quote/ICOLCAP.CL/" target="_blank" rel="noopener">iShares MSCI COLCAP (BVC), Yahoo Finance</a> · ' +
      '<a href="https://fred.stlouisfed.org/series/SP500" target="_blank" rel="noopener">S&amp;P 500, FRED</a> · ' +
      '<a href="https://www.datos.gov.co/Econom-a-y-Finanzas/Tasa-de-Cambio-Representativa-del-Mercado-Historic/mcec-87by" target="_blank" rel="noopener">TRM, Superintendencia Financiera</a>. ' +
      L("Desde el ", "From ") + UI.date(st) + ".";
  };
})();
