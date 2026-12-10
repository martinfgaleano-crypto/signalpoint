/* SignalPoint calculators: shared page helpers (language, number formats, inputs).
   Language: ?lang=en|es, else the choice saved by the main site (localStorage "signalpoint.lang"), else Spanish. */
(function () {
  "use strict";
  var KEY = "signalpoint.lang";
  var lang = "es";
  try {
    var q = /[?&]lang=(en|es)\b/.exec(location.search);
    if (q) lang = q[1];
    else { var s = localStorage.getItem(KEY); if (s === "en" || s === "es") lang = s; }
  } catch (e) {}

  var UI = {
    lang: function () { return lang; },
    L: function (es, en) { return lang === "en" ? en : es; },
    num: function (id) { var el = document.getElementById(id); return el ? SPCalc.parseNum(el.value) : NaN; },
    cop: function (n) {
      if (!isFinite(n)) return "—";
      var r = Math.round(n);
      return lang === "en" ? "COP " + r.toLocaleString("en-US") : "$" + r.toLocaleString("es-CO");
    },
    usd: function (n) {
      if (!isFinite(n)) return "—";
      var o = { minimumFractionDigits: n % 1 ? 2 : 0, maximumFractionDigits: 2 };
      return "US$" + n.toLocaleString(lang === "en" ? "en-US" : "es-CO", o);
    },
    pct: function (x, d) {
      if (!isFinite(x)) return "—";
      var t = (x * 100).toFixed(d == null ? 2 : d);
      return (lang === "en" ? t : t.replace(".", ",")) + "%";
    },
    dec: function (x, d) {
      var t = x.toLocaleString(lang === "en" ? "en-US" : "es-CO", { minimumFractionDigits: d, maximumFractionDigits: d });
      return t;
    },
    months: function (n) {
      if (!isFinite(n)) return UI.L("nunca", "never");
      var y = Math.floor(n / 12), m = n % 12, out = n + " " + UI.L(n === 1 ? "mes" : "meses", n === 1 ? "month" : "months");
      if (y > 0) out += " (" + y + " " + UI.L(y === 1 ? "año" : "años", y === 1 ? "year" : "years") + (m ? " " + UI.L("y", "and") + " " + m + " " + UI.L(m === 1 ? "mes" : "meses", m === 1 ? "month" : "months") : "") + ")";
      return out;
    },
    date: function (iso) {
      var p = String(iso).split("-");
      if (p.length !== 3) return iso;
      var es = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
      var en = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
      var mi = +p[1] - 1, d = +p[2];
      return lang === "en" ? en[mi] + " " + d + ", " + p[0] : d + " " + es[mi] + " " + p[0];
    },
    /* Swap every [data-en] element between its Spanish (original) and English text. */
    apply: function () {
      document.documentElement.lang = lang;
      var els = document.querySelectorAll("[data-en]");
      for (var i = 0; i < els.length; i++) {
        var el = els[i];
        if (el.getAttribute("data-es") == null) el.setAttribute("data-es", el.innerHTML);
        el.innerHTML = lang === "en" ? el.getAttribute("data-en") : el.getAttribute("data-es");
      }
      var ph = document.querySelectorAll("[data-en-ph]");
      for (var j = 0; j < ph.length; j++) {
        var p = ph[j];
        if (p.getAttribute("data-es-ph") == null) p.setAttribute("data-es-ph", p.getAttribute("placeholder") || "");
        p.setAttribute("placeholder", lang === "en" ? p.getAttribute("data-en-ph") : p.getAttribute("data-es-ph"));
      }
      var h = document.documentElement;
      if (h.getAttribute("data-title-es") == null) h.setAttribute("data-title-es", document.title);
      if (h.getAttribute("data-title-en")) document.title = lang === "en" ? h.getAttribute("data-title-en") : h.getAttribute("data-title-es");
      var b = document.getElementById("tolang");
      if (b) { b.textContent = lang === "es" ? "EN" : "ES"; b.setAttribute("aria-label", lang === "es" ? "Read in English" : "Leer en español"); }
    },
    setLang: function (l) {
      lang = l === "en" ? "en" : "es";
      try { localStorage.setItem(KEY, lang); } catch (e) {}
      try { if (/[?&]lang=/.test(location.search)) history.replaceState(null, "", location.pathname + location.search.replace(/([?&]lang=)(en|es)/, "$1" + lang) + location.hash); } catch (e) {}
      UI.apply();
      UI.run();
    },
    /* Two-button switch: <div class="seg" data-name="unit"><button data-v="m">…</button>… */
    seg: function (name) {
      var s = document.querySelector('.seg[data-name="' + name + '"] [aria-pressed="true"]');
      return s ? s.getAttribute("data-v") : null;
    },
    run: function () { if (typeof window.CALC_RUN === "function") window.CALC_RUN(); }
  };
  window.UI = UI;

  document.addEventListener("click", function (e) {
    var t = e.target.closest ? e.target.closest(".seg button, #tolang") : null;
    if (!t) return;
    if (t.id === "tolang") { UI.setLang(lang === "es" ? "en" : "es"); return; }
    var bs = t.parentNode.querySelectorAll("button");
    for (var i = 0; i < bs.length; i++) bs[i].setAttribute("aria-pressed", bs[i] === t ? "true" : "false");
    UI.run();
  });
  document.addEventListener("input", function () { UI.run(); });
  document.addEventListener("DOMContentLoaded", function () { UI.apply(); UI.run(); });
})();
