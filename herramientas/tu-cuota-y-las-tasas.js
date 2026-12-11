/* "Tu cuota y las tasas" page. Math lives in calc-core.js (SPCalc.rateSteps).
   Colombia: rate in EA (effective annual), pesos. United States: APR (monthly rate = APR / 12), dollars.
   The reader's numbers are kept only in this browser (localStorage "signalpoint.cuota"), one set per country.
   Country on the first visit: ?c=co|us, else the country chosen in the news ("signalpoint.news.country"),
   else United States when the page is in English and Colombia otherwise. */
(function () {
  "use strict";
  var L = UI.L, KEY = "signalpoint.cuota";
  var DEF = { co: { S: "10.000.000", r: "24", n: "36" }, us: { S: "20,000", r: "7", n: "60" } };
  var st = { c: null, co: null, us: null };
  try { var sv = JSON.parse(localStorage.getItem(KEY) || "null"); if (sv && typeof sv === "object") { st.c = sv.c; st.co = sv.co; st.us = sv.us; } } catch (e) {}
  var q = /[?&]c=(co|us)\b/.exec(location.search);
  if (q) st.c = q[1];
  if (st.c !== "co" && st.c !== "us") {
    var nc = null; try { nc = localStorage.getItem("signalpoint.news.country"); } catch (e) {}
    st.c = nc === "co" || nc === "us" ? nc : (UI.lang() === "en" ? "us" : "co");
  }
  var cur = null, ids = ["S", "r", "n"];
  function el(id) { return document.getElementById(id); }
  function fill(c) {
    var v = st[c] && typeof st[c] === "object" ? st[c] : DEF[c];
    if (v === DEF.us) v = { S: UI.lang() === "en" ? "20,000" : "20.000", r: "7", n: "60" }; /* default amount written the way the page language writes numbers */
    ids.forEach(function (k) { el(k).value = v[k] != null ? String(v[k]) : DEF[c][k]; });
  }
  function grab() { var o = {}; ids.forEach(function (k) { o[k] = el(k).value; }); return o; }
  function save() { try { localStorage.setItem(KEY, JSON.stringify({ c: cur, co: st.co, us: st.us })); } catch (e) {} }
  function setSeg(c) {
    var bs = document.querySelectorAll('.seg[data-name="c"] button');
    for (var i = 0; i < bs.length; i++) bs[i].setAttribute("aria-pressed", bs[i].getAttribute("data-v") === c ? "true" : "false");
  }
  setSeg(st.c);

  function money(x, us) { return us ? UI.usd(Math.round(x * 100) / 100) : UI.cop(x); }
  function signed(x, us) {
    var t = money(Math.abs(x), us);
    if (us ? Math.abs(x) < 0.005 : Math.abs(x) < 0.5) return money(0, us);
    return (x > 0 ? "+" : "−") + t;
  }
  function pts(d) { var a = Math.abs(d); return (d > 0 ? "+" : "−") + UI.dec(a, a % 1 ? 2 : 0).replace(/([.,]\d)0$/, "$1") + " " + L(a === 1 ? "punto" : "puntos", a === 1 ? "point" : "points"); }

  window.CALC_RUN = function () {
    var c = UI.seg("c") || st.c, us = c === "us";
    if (c !== cur) { if (cur) st[cur] = grab(); cur = c; fill(c); }
    el("lS").textContent = us ? L("Lo que todavía debes (dólares)", "What you still owe (dollars)") : L("Lo que todavía debes (pesos)", "What you still owe (pesos)");
    el("lr").textContent = us ? L("Tu tasa de hoy (APR %)", "Your rate today (APR %)") : L("Tu tasa de hoy (E.A. %)", "Your rate today (EA %)");
    el("hr").textContent = us
      ? L("La APR sale en tu extracto. Aquí la tasa del mes es la APR dividida entre 12.", "The APR is on your statement. Here the monthly rate is the APR divided by 12.")
      : L("La tasa efectiva anual sale en tu extracto. Si solo tienes la mensual, conviértela en la calculadora de tasa mensual a E.A.", "The effective annual rate is on your statement. If you only have the monthly rate, convert it with the monthly-to-EA calculator.");
    el("kinds").innerHTML = us
      ? L("En EE. UU. suelen ser a tasa variable las tarjetas de crédito (muchas siguen la tasa prime, que se mueve con la Fed), las hipotecas de tasa ajustable (ARM), las líneas de crédito sobre la vivienda (HELOC) y algunos créditos de negocio. Tu contrato dice si el tuyo lo es.",
          "In the US, variable-rate loans are usually credit cards (many follow the prime rate, which moves with the Fed), adjustable-rate mortgages (ARM), home equity lines of credit (HELOC) and some business loans. Your contract says whether yours is one.")
      : L("En Colombia suelen ser a tasa variable las tarjetas de crédito, los créditos de consumo o libre inversión atados a la IBR o la DTF, las hipotecas en tasa variable y algunos créditos de negocio. Tu extracto o tu contrato dice si el tuyo lo es.",
          "In Colombia, variable-rate loans are usually credit cards, consumer or personal loans tied to the IBR or the DTF, variable-rate mortgages and some business loans. Your statement or contract says whether yours is one.");
    st[c] = grab(); save();

    var S = UI.num("S"), r = UI.num("r"), n = Math.round(UI.num("n")), out = el("out");
    if (!(S > 0) || !(r >= 0) || !(r < 200) || !(n > 0) || n > 600) {
      out.innerHTML = '<p class="warn">' + L("Escribe lo que debes, tu tasa y los meses que te faltan (hasta 600) para ver la cuenta.", "Type what you owe, your rate and the months you have left (up to 600) to see the numbers.") + "</p>";
      return;
    }
    var x = SPCalc.rateSteps(S, r / 100, n, us ? "apr" : "ea");
    var rateTxt = function (v) { return UI.pct(v) + (us ? " APR" : L(" E.A.", " EA")); };
    function cell(w) {
      var k = w.monthly > 0 ? "up" : w.monthly < 0 ? "down" : "";
      return "<tr><td>" + pts(w.step) + "<small>" + rateTxt(w.rate) + "</small></td><td>" + money(w.pay, us) + '<small class="' + k + '">' + signed(w.monthly, us) + L(" al mes", " a month") + '</small></td><td class="' + k + '">' + signed(w.total, us) + "</td></tr>";
    }
    var body = x.rows.filter(function (w) { return w.step < 0; }).map(cell).join("") +
      '<tr class="now"><td>' + L("Hoy", "Today") + "<small>" + rateTxt(r / 100) + "</small></td><td>" + money(x.now, us) + "<small>" + L("tu cuota", "your payment") + "</small></td><td>—</td></tr>" +
      x.rows.filter(function (w) { return w.step > 0; }).map(cell).join("");
    var up = x.rows.filter(function (w) { return w.step === 0.25; })[0];
    out.innerHTML = '<div class="res">' +
      '<div class="card wide"><small>' + L("Tu cuota hoy, con " + rateTxt(r / 100) + " y " + n + " meses", "Your payment today, at " + rateTxt(r / 100) + " over " + n + " months") + "</small><b>" + money(x.now, us) + L(" al mes", " a month") + "</b></div></div>" +
      (up ? "<p>" + L("Si tu tasa sube 0,25 puntos, pagarías <b>" + money(Math.abs(up.monthly), us) + " más al mes</b>, " + money(Math.abs(up.total), us) + " en los " + n + " meses que te faltan.",
                     "If your rate goes up 0.25 points, you would pay <b>" + money(Math.abs(up.monthly), us) + " more a month</b>, " + money(Math.abs(up.total), us) + " over the " + n + " months you have left.") + "</p>" : "") +
      '<div class="steps-w"><table class="steps"><thead><tr><th>' + L("Si tu tasa cambia", "If your rate moves") + "</th><th>" + L("Cuota al mes y diferencia", "Monthly payment and difference") + "</th><th>" + L("Diferencia en " + n + " meses", "Difference over " + n + " months") + "</th></tr></thead><tbody>" + body + "</tbody></table></div>" +
      '<p class="src">' + L("Verde: pagarías menos. Rojo: pagarías más. Total que pagarías hoy en " + n + " meses: ", "Green: you would pay less. Red: you would pay more. Total you would pay at today's rate over " + n + " months: ") + money(x.totalNow, us) + ".</p>";
  };
})();
