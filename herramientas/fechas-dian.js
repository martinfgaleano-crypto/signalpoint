/* "Tus fechas de la DIAN" page. Dates live in dian-2027.js (SPDian).
   The reader's two digits and choices are kept only in this browser (localStorage "signalpoint.dian").
   "Add to my calendar" builds an .ics file in the browser (nothing is uploaded) with two reminders per date:
   9 a.m. the day before and 8 a.m. the same day, like the site's calendar feed (tools/build_ics.py). */
(function () {
  "use strict";
  var L = UI.L, KEY = "signalpoint.dian";
  var nEl = document.getElementById("n"), out = document.getElementById("out");
  var boxes = [].slice.call(document.querySelectorAll(".kinds input"));
  try {
    var saved = JSON.parse(localStorage.getItem(KEY) || "null");
    if (saved && /^\d{1,2}$/.test(saved.d)) {
      nEl.value = saved.d;
      boxes.forEach(function (b) { b.checked = (saved.k || []).indexOf(b.value) >= 0; });
    }
  } catch (e) {}
  function today() { var d = new Date(); return d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2) + "-" + ("0" + d.getDate()).slice(-2); }
  function kinds() { return boxes.filter(function (b) { return b.checked; }).map(function (b) { return b.value; }); }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function ics(list) {
    var stamp = new Date().toISOString().replace(/[-:]/g, "").slice(0, 15) + "Z";
    var e = function (s) { return String(s).replace(/[\;,]/g, function (c) { return "\\" + c; }); };
    var src = "https://www.dian.gov.co/Paginas/CalendarioTributario.aspx";
    var lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Signal Point//Fechas DIAN 2027//" + UI.lang().toUpperCase(), "CALSCALE:GREGORIAN", "METHOD:PUBLISH"];
    list.forEach(function (x) {
      var d = x.date.replace(/-/g, ""), nx = new Date(x.date + "T12:00:00Z"); nx.setUTCDate(nx.getUTCDate() + 1);
      var title = L("Vence: ", "Due: ") + L(x.es, x.en);
      lines.push("BEGIN:VEVENT", "UID:dian-" + d + "-" + x.kind + "@signalpoint", "DTSTAMP:" + stamp,
        "DTSTART;VALUE=DATE:" + d, "DTEND;VALUE=DATE:" + nx.toISOString().slice(0, 10).replace(/-/g, ""),
        "SUMMARY:" + e(title), "DESCRIPTION:" + e(L("Fecha calculada del Decreto 2229 de 2023. Confírmala en la DIAN: ", "Date from Decreto 2229 de 2023. Check it with the DIAN: ") + src),
        "URL:" + src, "TRANSP:TRANSPARENT",
        "BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + e(L("Mañana: ", "Tomorrow: ") + title), "TRIGGER:-PT15H", "END:VALARM",
        "BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + e(L("Hoy: ", "Today: ") + title), "TRIGGER:PT8H", "END:VALARM", "END:VEVENT");
    });
    lines.push("END:VCALENDAR");
    return lines.join("\r\n") + "\r\n";
  }
  var last = [];
  function render() {
    var v = nEl.value.replace(/\D/g, "").slice(0, 2), k = kinds();
    try { localStorage.setItem(KEY, JSON.stringify({ d: v, k: k })); } catch (e) {}
    if (!v) { out.innerHTML = '<p class="note">' + L("Escribe los dos últimos dígitos de tu NIT.", "Type the last two digits of your NIT.") + "</p>"; return; }
    if (!k.length) { out.innerHTML = '<p class="note">' + L("Elige al menos una cosa que declaras.", "Choose at least one thing you file.") + "</p>"; return; }
    var all = SPDian.deadlines(v, k), t = today(), next = all.filter(function (x) { return x.date >= t; });
    var html = "";
    if (v.length < 2 && k.indexOf("renta") >= 0) html += '<p class="warn">' + L("La renta de personas naturales va por los <b>dos</b> últimos dígitos. Escribe los dos para verla.", "The individual income tax return goes by the <b>two</b> last digits. Type both to see it.") + "</p>";
    last = next;
    if (!next.length) { out.innerHTML = html; return; }
    var n0 = next[0];
    html += '<div class="res"><div class="card wide good"><small>' + L("Tu próxima fecha", "Your next date") + "</small><small>" + esc(L(n0.es, n0.en)) + "</small><b>" + UI.date(n0.date) + "</b></div></div>";
    html += '<ol class="ord dl">' + next.map(function (x) { return "<li><b>" + UI.date(x.date) + "</b> · " + esc(L(x.es, x.en)) + "</li>"; }).join("") + "</ol>";
    html += '<p><button id="dl" class="cta" type="button">' + L("Agregar a mi calendario", "Add to my calendar") + "</button></p>";
    html += '<p class="note">' + L("Se descarga un archivo con " + (next.length === 1 ? "tu fecha" : "tus " + next.length + " fechas") + ". Ábrelo y tu calendario (iPhone, Google, Outlook) te avisa el día antes a las 9 a. m. y el mismo día a las 8 a. m.", "A file with your " + (next.length === 1 ? "date" : next.length + " dates") + " downloads. Open it and your calendar (iPhone, Google, Outlook) reminds you at 9 a.m. the day before and 8 a.m. the same day.") + "</p>";
    out.innerHTML = html;
    document.getElementById("dl").addEventListener("click", function () {
      var b = new Blob([ics(last)], { type: "text/calendar;charset=utf-8" }), a = document.createElement("a");
      a.href = URL.createObjectURL(b); a.download = "fechas-dian-2027.ics"; document.body.appendChild(a); a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
    });
  }
  window.CALC_RUN = render;
  boxes.forEach(function (b) { b.addEventListener("change", render); });
  render();
  window.SPDianIcs = ics;
})();
