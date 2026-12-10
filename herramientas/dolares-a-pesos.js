/* Dollars-to-pesos page. Math lives in calc-core.js (SPCalc).
   The TRM is pre-filled from the site's published data (data branch, markets-live.json, series "usdcop",
   which the nightly job copies from the Superintendencia Financiera's TRM on datos.gov.co).
   If that file cannot be read, the reader types the TRM. */
(function () {
  "use strict";
  var L = UI.L;
  var DATA = "https://raw.githubusercontent.com/martinfgaleano-crypto/signalpoint/data/markets-live.json";
  var pub = null;          /* {value, date, name, url} once loaded */
  var typed = false;       /* the reader changed the TRM field */
  var tEl = document.getElementById("t"), srcEl = document.getElementById("tsrc");

  function srcLine() {
    if (pub && !typed) {
      srcEl.innerHTML = L("TRM del ", "TRM for ") + UI.date(pub.date) + ". " + L("Fuente: ", "Source: ") +
        '<a href="' + pub.url + '" target="_blank" rel="noopener">' + pub.name + "</a>. " +
        L("Puedes cambiarla.", "You can change it.");
    } else if (pub && typed) {
      srcEl.innerHTML = L("Escribiste tu propia TRM. La publicada del ", "You typed your own TRM. The published one for ") + UI.date(pub.date) +
        L(" es ", " is ") + UI.dec(pub.value, 2) + ' (<a href="' + pub.url + '" target="_blank" rel="noopener">' + L("fuente", "source") + "</a>).";
    } else {
      srcEl.textContent = L("Escribe la TRM del día.", "Type the TRM of the day.");
    }
  }
  tEl.addEventListener("input", function () { typed = true; });

  try {
    if (/^https?:/.test(location.protocol) && typeof fetch === "function") {
      fetch(DATA, { cache: "no-store" }).then(function (r) { return r.ok ? r.json() : null; }).then(function (j) {
        var u = j && j.markets && j.markets.usdcop, s = u && u.series, last = s && s[s.length - 1];
        if (!last || !(last[1] > 0) || !u.source || !u.source.url) return;
        pub = { date: last[0], value: last[1], name: u.source.name, url: u.source.url };
        if (!typed && !tEl.value) tEl.value = UI.dec(pub.value, 2);
        UI.run();
      }).catch(function () {});
    }
  } catch (e) {}

  function card(label, value, cls) {
    return '<div class="card' + (cls ? " " + cls : "") + '"><small>' + label + "</small><b>" + value + "</b></div>";
  }

  window.CALC_RUN = function () {
    srcLine();
    var A = UI.num("A"), t = UI.num("t"), p = UI.num("p") || 0, F = UI.num("F") || 0, s = UI.num("s") || 0, sr = UI.num("sr");
    var out = document.getElementById("out"), sEl = document.getElementById("s");
    if (t > 0 && sr > 0) { s = (1 - sr / t) * 100; sEl.disabled = true; sEl.value = UI.dec(s, 2); }
    else sEl.disabled = false;
    if (!(A > 0) || !(t > 0)) {
      out.innerHTML = '<p class="warn">' + L("Escribe los dólares y la TRM para ver la cuenta.", "Type the dollars and the TRM to see the numbers.") + "</p>";
      return;
    }
    var x = SPCalc.remit(A, t, p / 100, F, s / 100);
    var w = function (v) { return x.ideal > 0 ? Math.max(0, v / x.ideal * 100).toFixed(2) + "%" : "0"; };
    out.innerHTML = '<div class="res">' +
      card(L("Te llegan", "You receive"), UI.cop(x.received), "good wide") +
      card(L("Se queda en el camino", "Stays along the way"), UI.cop(x.lost) + '<small style="margin-top:4px">' + UI.pct(x.lostShare, 2) + L(" de lo que valen tus dólares a la TRM", " of what your dollars are worth at the TRM") + "</small>", "bad wide") +
      card(L("En comisiones", "In fees"), UI.cop(x.feeCop)) +
      card(L("En la tasa de cambio", "In the exchange rate"), UI.cop(x.spreadCop)) +
      "</div>" +
      '<div class="bar" role="img" aria-label="' + L("Reparto de tus dólares", "Where your dollars go") + '"><span style="width:' + w(x.received) + ';background:#0B7A43"></span><span style="width:' + w(x.feeCop) + ';background:#B42318"></span><span style="width:' + w(x.spreadCop) + ';background:#F79009"></span></div>' +
      '<div class="leg"><span><i style="background:#0B7A43"></i>' + L("Te llega", "You receive") + "</span><span><i style=\"background:#B42318\"></i>" + L("Comisiones", "Fees") + "</span><span><i style=\"background:#F79009\"></i>" + L("Tasa de cambio", "Exchange rate") + "</span></div>" +
      '<p class="src">' + L("A la TRM tus ", "At the TRM your ") + UI.usd(A) + L(" valen ", " are worth ") + UI.cop(x.ideal) + ". " +
      L("Después de comisiones se cambian ", "After fees, ") + UI.usd(x.netUsd) + L(" a ", " are changed at ") + UI.dec(x.rate, 2) + L(" pesos por dólar.", " pesos per dollar.") + "</p>";
  };
})();
