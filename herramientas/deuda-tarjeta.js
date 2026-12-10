/* Credit card payoff page. Math lives in calc-core.js (SPCalc); this file only reads inputs and writes results. */
(function () {
  "use strict";
  var L = UI.L;
  var EX = [["A", "3.000.000", "2,1", "150.000"], ["B", "2.000.000", "1,8", "100.000"], ["C", "", "", ""]];
  var box = document.getElementById("debts"), html = "";
  EX.forEach(function (d, i) {
    html += '<p class="debt-h"><span data-en="Card ' + d[0] + '">Tarjeta ' + d[0] + '</span></p><div class="debt">' +
      '<label class="f"><span data-en="Owed">Saldo</span><input id="d' + i + 'b" inputmode="decimal" value="' + d[1] + '"></label>' +
      '<label class="f"><span data-en="Rate %">Tasa %</span><input id="d' + i + 'r" inputmode="decimal" value="' + d[2] + '"></label>' +
      '<label class="f"><span data-en="Minimum">Mínimo</span><input id="d' + i + 'm" inputmode="decimal" value="' + d[3] + '"></label></div>';
  });
  box.innerHTML = html;

  function monthly(rPct, unit) {
    var r = rPct / 100;
    return unit === "ea" ? SPCalc.eaToMonthly(r) : r;
  }
  function card(label, value, cls) {
    return '<div class="card' + (cls ? " " + cls : "") + '"><small>' + label + "</small><b>" + value + "</b></div>";
  }

  window.CALC_RUN = function () {
    var unit = UI.seg("unit") || "m";
    var B = UI.num("B"), rp = UI.num("r"), q = UI.num("q"), x = UI.num("x") || 0;
    var out = document.getElementById("out"), out2 = document.getElementById("out2"), out3 = document.getElementById("out3");
    if (!(B > 0) || !(rp >= 0) || !(q > 0)) {
      out.innerHTML = '<p class="warn">' + L("Escribe el saldo, la tasa y la cuota para ver la cuenta.", "Type the balance, the rate and the payment to see the numbers.") + "</p>";
      out2.innerHTML = "";
    } else {
      var m = monthly(rp, unit), a = SPCalc.payoff(B, m, q);
      var rateLine = '<p class="src">' + (unit === "ea"
        ? L("Tasa mensual equivalente: ", "Equivalent monthly rate: ") + UI.pct(m, 3)
        : L("Tasa efectiva anual equivalente: ", "Equivalent annual rate (EA): ") + UI.pct(SPCalc.monthlyToEa(m), 2)) + "</p>";
      if (a.never) {
        out.innerHTML = '<p class="warn"><b>' + L("Con esa cuota la deuda no se acaba.", "With that payment the debt never ends.") + "</b> " +
          L("Los intereses del primer mes son ", "First-month interest is ") + UI.cop(a.minToCover) + ". " +
          L("Para que el saldo baje, la cuota tiene que ser mayor que eso.", "For the balance to go down, the payment has to be more than that.") + "</p>" + rateLine;
      } else {
        out.innerHTML = '<div class="res">' +
          card(L("Terminas de pagar en", "Paid off in"), UI.months(a.months), "wide") +
          card(L("Pagas en intereses", "You pay in interest"), UI.cop(a.interest), "bad") +
          card(L("Pagas en total", "You pay in total"), UI.cop(a.total)) + "</div>" + rateLine;
      }
      var b = SPCalc.payoff(B, m, q + x);
      if (!(x > 0)) out2.innerHTML = "";
      else if (b.never) out2.innerHTML = '<p class="warn">' + L("Aun pagando ", "Even paying ") + UI.cop(q + x) + L(" al mes, la cuota no cubre los intereses.", " a month, the payment does not cover the interest.") + "</p>";
      else {
        var saved = a.never ? null : a.interest - b.interest, fewer = a.never ? null : a.months - b.months;
        out2.innerHTML = '<div class="res">' +
          card(L("Pagando ", "Paying ") + UI.cop(q + x) + L(" al mes terminas en", " a month, paid off in"), UI.months(b.months), "wide") +
          card(L("Intereses", "Interest"), UI.cop(b.interest)) +
          (saved == null
            ? card(L("Diferencia", "Difference"), L("Con la cuota de arriba no terminas; con esta sí.", "With the payment above it never ends; with this one it does."), "good")
            : card(L("Te ahorras en intereses", "Interest you save"), UI.cop(saved) + '<small style="margin-top:4px">' + fewer + " " + L(fewer === 1 ? "mes menos" : "meses menos", fewer === 1 ? "month sooner" : "months sooner") + "</small>", "good")) +
          "</div>";
      }
    }

    /* Several cards */
    var ds = [];
    EX.forEach(function (d, i) {
      var b = UI.num("d" + i + "b"), r = UI.num("d" + i + "r"), mn = UI.num("d" + i + "m");
      if (b > 0 && r >= 0) ds.push({ name: L("Tarjeta ", "Card ") + d[0], balance: b, m: monthly(r, unit), min: mn > 0 ? mn : 0, rate: r });
    });
    var budget = UI.num("budget");
    if (ds.length < 2) { out3.innerHTML = '<p class="note">' + L("Escribe al menos dos tarjetas para ver el orden.", "Type at least two cards to see the order.") + "</p>"; return; }
    if (!(budget > 0)) { out3.innerHTML = '<p class="warn">' + L("Escribe el total que pagas al mes.", "Type the total you pay each month.") + "</p>"; return; }
    var av = SPCalc.avalanche(ds, budget);
    var ord = '<p style="margin:12px 0 0"><b>' + L("Orden por tasa, de la más alta a la más baja:", "Order by rate, highest to lowest:") + '</b></p><ol class="ord">' +
      av.order.map(function (d) {
        var src = ds[d.k];
        return "<li>" + src.name + " — " + UI.dec(src.rate, 2) + "% " + (unit === "ea" ? "E.A." : L("mensual", "monthly")) + " · " + UI.cop(src.balance) + "</li>";
      }).join("") + "</ol>";
    if (av.never) {
      out3.innerHTML = ord + '<p class="warn">' + (av.short > 0
        ? L("El total no alcanza para los mínimos: faltan ", "The total does not cover the minimums: short by ") + UI.cop(av.short) + L(" al mes.", " a month.")
        : L("Con ese total las deudas no se acaban: los intereses crecen más rápido que los pagos.", "With that total the debts never end: interest grows faster than the payments.")) + "</p>";
      return;
    }
    out3.innerHTML = ord + '<div class="res">' +
      card(L("Con ese orden y ", "With that order and ") + UI.cop(budget) + L(" al mes, terminas en", " a month, all paid off in"), UI.months(av.months), "wide") +
      card(L("Intereses en total", "Total interest"), UI.cop(av.interest), "bad") +
      card(L("Pagas en total", "You pay in total"), UI.cop(ds.reduce(function (s, d) { return s + d.balance; }, 0) + av.interest)) + "</div>";
  };
})();
