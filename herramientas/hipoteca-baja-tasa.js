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
    var out3 = document.getElementById("out3"), ru = UI.num("ru"), rf = UI.num("rf"), inf2 = UI.num("inf2");
    if (out3) {
      if (!(S > 0) || !(n > 0) || !(ru >= 0) || !(rf >= 0) || !(inf2 > -100)) {
        out3.innerHTML = '<p class="warn">' + L("Escribe el saldo y los meses arriba, y las dos tasas y la inflación aquí.", "Type the balance and months above, and both rates and the inflation here.") + "</p>";
      } else {
        var u = SPCalc.uvrVsFixed(S, ru / 100, inf2 / 100, rf / 100, n), uvrDear = u.equivEa > rf / 100;
        out3.innerHTML = '<div class="res">' +
          card(L("Crédito en UVR: cuota el primer mes", "UVR loan: first payment"), UI.cop(u.uvrFirst)) +
          card(L("Tasa fija: cuota todos los meses", "Fixed rate: payment every month"), UI.cop(u.fixed)) +
          card(L("UVR: cuota dentro de 12 meses", "UVR: payment in 12 months"), UI.cop(u.uvrYear)) +
          card(L("UVR: la última cuota", "UVR: the last payment"), UI.cop(u.uvrLast)) +
          card(L("Con " + UI.dec(inf2, 1) + "% de inflación, tu crédito en UVR cuesta como una tasa en pesos de", "With " + UI.dec(inf2, 1) + "% inflation, your UVR loan costs like a peso rate of"), UI.pct(u.equivEa) + L(" E.A.", " EA"), "wide " + (uvrDear ? "bad" : "good")) +
          "</div>" +
          "<p>" + L("Si la inflación promedio de los años que te faltan queda <b>por encima de " + UI.pct(u.breakEven) + "</b>, el crédito en UVR termina costando más que la tasa fija de " + UI.dec(rf, 2) + "%. Si queda por debajo, cuesta menos.",
                    "If average inflation over the years you have left stays <b>above " + UI.pct(u.breakEven) + "</b>, the UVR loan ends up costing more than the " + UI.dec(rf, 2) + "% fixed rate. Below it, it costs less.") + "</p>" +
          '<p class="src">' + L("Suma de todas las cuotas: ", "All payments added up: ") + UI.cop(u.uvrTotal) + L(" en UVR y ", " in UVR and ") + UI.cop(u.fixedTotal) + L(" a tasa fija (pesos de años distintos).", " at the fixed rate (pesos from different years).") + "</p>";
      }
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
