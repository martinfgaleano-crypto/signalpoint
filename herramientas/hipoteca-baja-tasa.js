/* Mortgage rate comparison page. Math lives in calc-core.js (SPCalc). */
(function () {
  "use strict";
  var L = UI.L;
  function card(label, value, cls) {
    return '<div class="card' + (cls ? " " + cls : "") + '"><small>' + label + "</small><b>" + value + "</b></div>";
  }
  window.CALC_RUN = function () {
    var S = UI.num("S"), r1 = UI.num("r1"), r2 = UI.num("r2"), n = Math.round(UI.num("n"));
    var out = document.getElementById("out"), out2 = document.getElementById("out2");
    if (!(S > 0) || !(r1 >= 0) || !(r2 >= 0) || !(n > 0)) {
      out.innerHTML = '<p class="warn">' + L("Escribe el saldo, las dos tasas y los meses para ver la cuenta.", "Type the balance, both rates and the months to see the numbers.") + "</p>";
    } else {
      var x = SPCalc.refinance(S, r1 / 100, r2 / 100, n), down = x.monthly >= 0;
      out.innerHTML = '<div class="res">' +
        card(L("Cuota con ", "Payment at ") + UI.dec(r1, 2) + "%", UI.cop(x.now)) +
        card(L("Cuota con ", "Payment at ") + UI.dec(r2, 2) + "%", UI.cop(x.next)) +
        card(down ? L("Pagarías menos cada mes", "You would pay less each month") : L("Pagarías más cada mes", "You would pay more each month"), UI.cop(Math.abs(x.monthly)), down ? "good" : "bad") +
        card(down ? L("Ahorro total en " + n + " meses", "Total saved over " + n + " months") : L("Pagarías de más en " + n + " meses", "Extra paid over " + n + " months"), UI.cop(Math.abs(x.total)), down ? "good" : "bad") +
        "</div>" +
        '<p class="src">' + L("Total que pagarías: ", "Total you would pay: ") + UI.cop(x.totalNow) + L(" con la tasa de hoy y ", " at today's rate and ") + UI.cop(x.totalNew) + L(" con la otra.", " at the other one.") + "</p>";
    }
    var qu = UI.num("qu"), uvr = UI.num("uvr"), inf = UI.num("inf");
    if (!(qu > 0) || !(uvr > 0)) { out2.innerHTML = ""; return; }
    var now = qu * uvr, h = '<div class="res">' + card(L("Tu cuota hoy en pesos", "Your payment today in pesos"), UI.cop(now), isFinite(inf) ? "" : "wide");
    if (isFinite(inf)) {
      var later = now * (1 + inf / 100);
      h += card(L("En 12 meses, con " + UI.dec(inf, 1) + "% de inflación", "In 12 months, with " + UI.dec(inf, 1) + "% inflation"), UI.cop(later)) +
        card(L("Diferencia por cuota", "Difference per payment"), (later >= now ? "+" : "−") + UI.cop(Math.abs(later - now)), "wide");
    }
    out2.innerHTML = h + "</div>";
  };
})();
