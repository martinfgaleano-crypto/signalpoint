/* PROTOTIPO, se tira a la basura. No va a main.
   Pregunta: ¿cómo se deben ver las 6 secciones sin los recuadros grandes de color?
   Tres estilos sobre la página real, con ?variant=A|B|C (0 = como está hoy).
   La barra flotante solo aparece cuando la URL trae ?variant=. */
(function () {
  var q = new URLSearchParams(location.search), v = q.get("variant");
  if (!v) return;
  var NAMES = { "0": "Hoy (como está)", A: "Periódico", B: "App sobria", C: "Tablero" };
  var KEYS = ["0", "A", "B", "C"];
  if (!NAMES[v]) v = "0";
  document.documentElement.setAttribute("data-proto", v);

  var P = 'html:not([data-proto="0"])';
  var css = [
    /* ---------- Base común a A, B y C: fuera degradados y burbujas ---------- */
    P + " body[data-view] .strip," + P + " .hm-band{background:none!important;color:var(--ink)!important;border-radius:0!important;box-shadow:none!important;overflow:visible}",
    P + " body[data-view] .strip:before," + P + " body[data-view] .strip:after{display:none!important}",
    P + " body[data-view] .strip p," + P + " body[data-view] .strip b," + P + " body[data-view] .strip h1," + P + " body[data-view] .strip h2," + P + " body[data-view] .strip .facts," + P + " .hm-band h1," + P + " .hm-band p{color:var(--ink)!important;opacity:1!important}",
    P + " body[data-view] .strip .facts," + P + " body[data-view] .strip>p," + P + " .hm-band .hm-what," + P + " .hm-band .hm-who," + P + " .hm-band .hm-eye{color:var(--muted)!important}",
    P + " body[data-view] .strip .linkish," + P + " .hm-band .linkish," + P + " .hm-who .linkish{color:var(--accent)!important}",
    P + " .hm-band .pc-pick," + P + " body[data-view] .strip .pc-pick{background:var(--sunk)!important;border:1px solid var(--line)!important}",
    P + " .hm-band .pc-pick button," + P + " body[data-view] .strip .pc-pick button{background:none!important;color:var(--muted)!important;border:0!important}",
    P + " .hm-band .pc-pick button[aria-pressed=true]," + P + " body[data-view] .strip .pc-pick button[aria-pressed=true]{background:var(--ink)!important;color:#fff!important}",
    P + " .s19-d," + P + " .s19-d.tbd{background:var(--ink)!important}",
    P + " .s19-sec>h2:before," + P + " .pc-sec:before{background:var(--ink)!important}",
    P + " .pc-ring," + P + " .pb-ring{background:var(--line)!important}",
    P + " .pb-in," + P + " .pc-sti.main .pc-ring>span{background:var(--ink)!important}",
    P + " .pc-tile{background:var(--surface)!important}",
    P + " .btn:not(.ghost){background:var(--ink)!important;color:#fff!important;box-shadow:none!important}",
    P + " .lh-next.s17-hero{background:var(--surface)!important;color:var(--ink)!important;box-shadow:none!important}",
    P + " .lh-next.s17-hero *{color:var(--ink)!important}",
    P + " .lh-next.s17-hero p{color:var(--muted)!important}",
    P + " .lh-next.s17-hero .btn{background:var(--ink)!important;color:#fff!important}",
    P + " .pf-sim{background:none!important;color:var(--muted)!important;padding:0!important}",

    /* ---------- A · Periódico: sin cajas; títulos con serifa, líneas finas ---------- */
    'html[data-proto="A"]{--bg:#FBFAF7;--sunk:#F1EFEA;--line:rgba(20,20,20,.14);--accent:#1B3A8C}',
    'html[data-proto="A"] body{background:#FBFAF7!important}',
    'html[data-proto="A"] body[data-view] .strip,html[data-proto="A"] .hm-band{padding:16px 0 18px!important;margin:8px 0 14px!important;border-top:3px solid var(--ink)!important;border-bottom:1px solid var(--line)!important}',
    'html[data-proto="A"] body[data-view] .strip h1,html[data-proto="A"] .hm-band h1,html[data-proto="A"] h2{font-family:Georgia,"Times New Roman",serif!important;font-weight:700!important;letter-spacing:-.01em!important}',
    'html[data-proto="A"] body[data-view] .strip h1,html[data-proto="A"] .hm-band h1{font-size:30px!important}',
    'html[data-proto="A"] .hm-eye{font-size:12px!important;letter-spacing:.12em!important}',
    'html[data-proto="A"] .hm-today,html[data-proto="A"] .hm-val,html[data-proto="A"] .hm-v,html[data-proto="A"] .hm-act,html[data-proto="A"] .hm-next,html[data-proto="A"] .pc-tile,html[data-proto="A"] details.s16-fold,html[data-proto="A"] .s15-card,html[data-proto="A"] .s19-ev,html[data-proto="A"] details.s19-fold,html[data-proto="A"] details.s15-old,html[data-proto="A"] .unit,html[data-proto="A"] .paper,html[data-proto="A"] .pf-t,html[data-proto="A"] .pf-realrow,html[data-proto="A"] .lh-next.s17-hero,html[data-proto="A"] .nw-sw{background:transparent!important;box-shadow:none!important;border:0!important;border-top:1px solid var(--line)!important;border-radius:0!important}',
    'html[data-proto="A"] .pc-grid{gap:0!important}',
    'html[data-proto="A"] .pc-tile{padding:14px 10px 14px 0!important}',
    'html[data-proto="A"] .pc-tile:nth-child(odd){border-right:1px solid var(--line)!important}',
    'html[data-proto="A"] .pc-tile:nth-child(even){padding-left:14px!important}',
    'html[data-proto="A"] .s15-card,html[data-proto="A"] .s19-ev,html[data-proto="A"] details.s16-fold,html[data-proto="A"] .unit,html[data-proto="A"] .paper,html[data-proto="A"] .pf-t{padding-left:0!important;padding-right:0!important}',
    'html[data-proto="A"] .s15-card h3,html[data-proto="A"] .s15-card b,html[data-proto="A"] .s19-ev h3{font-family:Georgia,serif!important}',
    'html[data-proto="A"] .hm-big,html[data-proto="A"] .pc-v{font-family:Georgia,serif!important}',
    'html[data-proto="A"] .btn,html[data-proto="A"] .pf-go button,html[data-proto="A"] button.pf-t:not(.ghost) .btn{border-radius:4px!important}',
    'html[data-proto="A"] .s19-d{background:none!important;color:var(--ink)!important;border:1px solid var(--ink)!important;border-radius:2px!important}',
    'html[data-proto="A"] .s19-d *{color:var(--ink)!important}',
    'html[data-proto="A"] .s19-sec>h2:before,html[data-proto="A"] .pc-sec:before{display:none!important}',
    'html[data-proto="A"] .s19-sec>h2,html[data-proto="A"] .pc-sec{text-transform:uppercase;font-family:var(--body)!important;font-size:12px!important;letter-spacing:.12em!important;color:var(--ink)!important;border-bottom:2px solid var(--ink);padding-bottom:6px}',

    /* ---------- B · App sobria: fondo gris, tarjetas blancas sin sombra, listas agrupadas ---------- */
    'html[data-proto="B"]{--bg:#F2F2F7;--sunk:#E5E5EA;--line:rgba(60,60,67,.14);--accent:#0A60FF}',
    'html[data-proto="B"] body{background:#F2F2F7!important}',
    'html[data-proto="B"] body[data-view] .strip,html[data-proto="B"] .hm-band{padding:6px 2px 4px!important;margin:10px 0 16px!important}',
    'html[data-proto="B"] body[data-view] .strip h1,html[data-proto="B"] .hm-band h1{font-family:var(--display)!important;font-size:30px!important;font-weight:800!important;letter-spacing:-.025em!important;margin:0 0 6px!important}',
    'html[data-proto="B"] .hm-eye{text-transform:none!important;letter-spacing:0!important;font-size:14px!important;font-weight:600!important}',
    'html[data-proto="B"] .hm-today,html[data-proto="B"] .hm-val,html[data-proto="B"] .hm-act,html[data-proto="B"] .hm-next,html[data-proto="B"] .pc-tile,html[data-proto="B"] details.s16-fold,html[data-proto="B"] .s15-card,html[data-proto="B"] .s19-ev,html[data-proto="B"] details.s19-fold,html[data-proto="B"] details.s15-old,html[data-proto="B"] .unit,html[data-proto="B"] .paper,html[data-proto="B"] .pf-t,html[data-proto="B"] .pf-realrow,html[data-proto="B"] .lh-next.s17-hero{background:#fff!important;box-shadow:none!important;border:0!important;border-radius:16px!important}',
    'html[data-proto="B"] .hm-v{background:#F2F2F7!important;border:0!important;box-shadow:none!important;border-radius:12px!important}',
    /* filas plegables agrupadas en una sola lista, como Ajustes del iPhone */
    'html[data-proto="B"] details.s16-fold:has(+details.s16-fold),html[data-proto="B"] details.s19-fold:has(+details.s19-fold){border-bottom-left-radius:0!important;border-bottom-right-radius:0!important;margin-bottom:0!important}',
    'html[data-proto="B"] details.s16-fold+details.s16-fold,html[data-proto="B"] details.s19-fold+details.s19-fold{border-top-left-radius:0!important;border-top-right-radius:0!important;margin-top:0!important;border-top:1px solid var(--line)!important}',
    'html[data-proto="B"] .s19-d{background:#EAF0FF!important;color:var(--accent)!important;border-radius:12px!important}',
    'html[data-proto="B"] .s19-d *{color:var(--accent)!important}',
    'html[data-proto="B"] .s19-sec>h2:before,html[data-proto="B"] .pc-sec:before{display:none!important}',
    'html[data-proto="B"] .s19-sec>h2{font-size:20px!important;font-weight:700!important}',
    'html[data-proto="B"] .btn:not(.ghost){background:var(--accent)!important;border-radius:12px!important}',
    'html[data-proto="B"] .lh-next.s17-hero .btn{background:var(--accent)!important}',
    'html[data-proto="B"] .pb-in,html[data-proto="B"] .pc-sti.main .pc-ring>span{background:var(--accent)!important}',

    /* ---------- C · Tablero: barra oscura de borde a borde, datos densos, cifras monoespaciadas ---------- */
    'html[data-proto="C"]{--bg:#EDEFF3;--sunk:#E3E6EC;--line:#D5DAE1;--accent:#1F4FE0}',
    'html[data-proto="C"] body{background:#EDEFF3!important}',
    'html[data-proto="C"] body[data-view] .strip,html[data-proto="C"] .hm-band{background:#0B1026!important;margin:0 calc(50% - 50vw) 14px!important;padding:16px max(20px,calc(50vw - 50% + 20px)) 16px!important;border-radius:0!important}',
    'html[data-proto="C"] body[data-view] .strip h1,html[data-proto="C"] .hm-band h1{color:#fff!important;font-family:var(--display)!important;font-size:22px!important;font-weight:700!important;letter-spacing:-.01em!important;margin:0 0 4px!important}',
    'html[data-proto="C"] body[data-view] .strip p,html[data-proto="C"] body[data-view] .strip .facts,html[data-proto="C"] .hm-band p,html[data-proto="C"] .hm-band .hm-what,html[data-proto="C"] .hm-band .hm-who,html[data-proto="C"] .hm-band .hm-eye{color:#AEB7CC!important;font-size:14px!important}',
    'html[data-proto="C"] body[data-view] .strip .linkish,html[data-proto="C"] .hm-band .linkish{color:#fff!important}',
    'html[data-proto="C"] .hm-band .pc-pick,html[data-proto="C"] body[data-view] .strip .pc-pick{background:rgba(255,255,255,.08)!important;border-color:rgba(255,255,255,.18)!important}',
    'html[data-proto="C"] .hm-band .pc-pick button,html[data-proto="C"] body[data-view] .strip .pc-pick button{color:#AEB7CC!important}',
    'html[data-proto="C"] .hm-band .pc-pick button[aria-pressed=true],html[data-proto="C"] body[data-view] .strip .pc-pick button[aria-pressed=true]{background:#fff!important;color:#0B1026!important}',
    'html[data-proto="C"] .hm-today,html[data-proto="C"] .hm-val,html[data-proto="C"] .hm-v,html[data-proto="C"] .hm-act,html[data-proto="C"] .hm-next,html[data-proto="C"] .pc-tile,html[data-proto="C"] details.s16-fold,html[data-proto="C"] .s15-card,html[data-proto="C"] .s19-ev,html[data-proto="C"] details.s19-fold,html[data-proto="C"] details.s15-old,html[data-proto="C"] .unit,html[data-proto="C"] .paper,html[data-proto="C"] .pf-t,html[data-proto="C"] .pf-realrow,html[data-proto="C"] .lh-next.s17-hero{background:#fff!important;box-shadow:none!important;border:1px solid var(--line)!important;border-radius:6px!important}',
    'html[data-proto="C"] .pc-grid{gap:6px!important}',
    'html[data-proto="C"] .pc-tile{padding:10px 12px!important}',
    'html[data-proto="C"] .pc-n,html[data-proto="C"] .hm-k,html[data-proto="C"] .hm-eye{text-transform:uppercase!important;letter-spacing:.08em!important;font-size:11.5px!important;font-weight:700!important;color:#5B6477!important}',
    'html[data-proto="C"] .pc-v,html[data-proto="C"] .hm-big,html[data-proto="C"] .hm-big *{font-family:var(--mono)!important;letter-spacing:-.03em!important}',
    'html[data-proto="C"] .s19-d{background:#0B1026!important;border-radius:4px!important}',
    'html[data-proto="C"] .s19-sec>h2:before,html[data-proto="C"] .pc-sec:before{width:4px!important;border-radius:0!important;background:var(--accent)!important}',
    'html[data-proto="C"] .s19-sec>h2{text-transform:uppercase;font-size:12.5px!important;letter-spacing:.1em!important;color:#5B6477!important}',
    'html[data-proto="C"] .btn:not(.ghost){background:var(--accent)!important;border-radius:6px!important}',
    'html[data-proto="C"] .lh-next.s17-hero .btn{background:var(--accent)!important}',

    /* encabezado de la unidad de Aprende: sin bloque azul */
    'html[data-proto="A"] .unit-h,html[data-proto="B"] .unit-h{background:#fff!important;color:var(--ink)!important;border:1px solid var(--line)!important;border-bottom-width:1px!important}',
    'html[data-proto="A"] .unit-h{background:transparent!important;border:0!important;border-top:3px solid var(--ink)!important;border-radius:0!important;padding-left:0!important}',
    'html[data-proto="A"] .unit-h *,html[data-proto="B"] .unit-h *{color:var(--ink)!important}',
    'html[data-proto="A"] .unit-h .u-ic,html[data-proto="B"] .unit-h .u-ic{background:var(--sunk)!important}',
    'html[data-proto="A"] .unit-h .u-p,html[data-proto="B"] .unit-h .u-p{background:var(--sunk)!important}',
    'html[data-proto="A"] .unit-h .u-p i,html[data-proto="B"] .unit-h .u-p i{background:var(--accent)!important}',
    'html[data-proto="A"] .unit-h .freetag,html[data-proto="B"] .unit-h .freetag{background:var(--sunk)!important}',
    'html[data-proto="C"] .unit-h{background:#0B1026!important;border-bottom-width:0!important;border-radius:6px!important}',

    'html[data-proto="C"] body[data-view] .strip .s17-prog,html[data-proto="C"] body[data-view] .strip .s17-prog *{color:#AEB7CC!important}',
    'html[data-proto="C"] body[data-view] .strip .lh-next p{color:var(--muted)!important}',

    /* ---------- barra del prototipo (no es parte del diseño) ---------- */
    '#proto-bar{position:fixed;left:50%;bottom:86px;transform:translateX(-50%);z-index:99999;display:flex;align-items:center;gap:4px;background:#FFE14D;color:#111;border:2px solid #111;border-radius:99px;padding:4px;font:700 14px/1 -apple-system,sans-serif;box-shadow:0 6px 20px rgba(0,0,0,.35)}',
    '#proto-bar button{border:0;background:#111;color:#FFE14D;width:34px;height:34px;border-radius:50%;font:700 18px/1 sans-serif;cursor:pointer}',
    '#proto-bar span{padding:0 10px;white-space:nowrap}'
  ].join("\n");

  var st = document.createElement("style");
  st.id = "proto-style";
  st.textContent = css;
  document.head.appendChild(st);

  function go(d) {
    var i = (KEYS.indexOf(v) + d + KEYS.length) % KEYS.length;
    q.set("variant", KEYS[i]);
    location.replace(location.pathname + "?" + q.toString() + location.hash);
  }
  function bar() {
    var b = document.createElement("div");
    b.id = "proto-bar";
    b.innerHTML = '<button aria-label="Anterior">‹</button><span>' + (v === "0" ? "Hoy" : v) + " · " + NAMES[v] + '</span><button aria-label="Siguiente">›</button>';
    b.children[0].onclick = function () { go(-1); };
    b.children[2].onclick = function () { go(1); };
    document.body.appendChild(b);
  }
  if (document.body) bar(); else document.addEventListener("DOMContentLoaded", bar);
  document.addEventListener("keydown", function (e) {
    var t = e.target;
    if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable)) return;
    if (e.key === "ArrowLeft") go(-1);
    if (e.key === "ArrowRight") go(1);
  });
})();
