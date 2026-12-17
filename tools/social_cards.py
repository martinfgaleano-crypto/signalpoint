"""Render shareable 1080x1350 images (Instagram, TikTok, X) for recently published briefs, in English and Spanish.
Usage: python3 tools/social_cards.py <drafts_dir>. Writes <drafts_dir>/social/<date>/<id>-<lang>.png and captions.md."""
import json, os, re, subprocess, sys, textwrap
from datetime import datetime, timezone, timedelta
from PIL import Image, ImageDraw, ImageFont

OUT = sys.argv[1] if len(sys.argv) > 1 else "d"
HERE = os.path.dirname(os.path.abspath(__file__))
F = lambda w, s: ImageFont.truetype(os.path.join(HERE, "fonts", f"Inter-{w}.otf"), s)
W, H, M = 1080, 1350, 84
BG, INK, DIM, MUTE, BLUE, UP, DOWN = (5, 6, 8), (255, 255, 255), (200, 204, 214), (130, 136, 150), (77, 116, 255), (61, 220, 132), (255, 107, 94)
L = {"en": {"src": "Source: ", "not": "Not investment advice", "who": "Who it affects", "mean": "What it means for you", "imp": {"favorable": "▲", "adverse": "▼", "mixed": "◆", "undetermined": "○"}},
     "es": {"src": "Fuente: ", "not": "No es asesoría de inversión", "who": "A quién afecta", "mean": "Qué significa para ti", "imp": {"favorable": "▲", "adverse": "▼", "mixed": "◆", "undetermined": "○"}}}
MON = {"en": ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"], "es": ["ene","feb","mar","abr","may","jun","jul","ago","sep","oct","nov","dic"]}

def wrap(draw, text, font, width, max_lines):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= width: cur = t
        else:
            lines.append(cur); cur = w
            if len(lines) == max_lines: break
    if len(lines) < max_lines and cur: lines.append(cur)
    if len(lines) == max_lines and " ".join(lines) != text.strip():
        while draw.textlength(lines[-1] + "…", font=font) > width: lines[-1] = lines[-1].rsplit(" ", 1)[0]
        lines[-1] += "…"
    return lines

# A period after an abbreviation ("EE. UU.", "U.S.", "Sr.") or a single capital does not end the sentence (Dec 17: "en EE.").
_END = re.compile(r"(?<!\bEE)(?<!\bUU)(?<!\bU\.S)(?<!\bSr)(?<!\bDr)(?<!\bNo)(?<!\b[A-Z])[.;]\s")
def first_sentence(s):
    m = _END.search(s)
    return s[:m.start()].rstrip(".") + "." if m else s

def card(b, lang):
    v = b if lang == "en" else {**b, **(b.get("es") or {})}
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    # line motif: a thin rising line in the accent colour along the top band
    d.rectangle([M, 236, M + 120, 242], fill=BLUE)   # accent bar; no chart line, so the card never implies a direction the news does not state
    d.ellipse([M - 2, 72, M + 22, 96], outline=INK, width=3); d.ellipse([M + 6, 80, M + 14, 88], fill=BLUE)
    d.text((M + 36, 66), "SignalPoint", font=F("SemiBold", 34), fill=INK)
    dt = datetime.strptime(b["eventDate"], "%Y-%m-%d"); ds = f"{dt.day} {MON[lang][dt.month-1]} {dt.year}" if lang == "es" else f"{MON[lang][dt.month-1]} {dt.day}, {dt.year}"
    d.text((W - M - d.textlength(ds, font=F("Regular", 28)), 72), ds, font=F("Regular", 28), fill=MUTE)
    y = 300
    tf = F("Bold", 66)
    for ln in wrap(d, v["title"], tf, W - 2 * M, 5): d.text((M, y), ln, font=tf, fill=INK); y += 78
    y += 26
    sf = F("Regular", 34)
    for ln in wrap(d, first_sentence(v.get("summary", "")), sf, W - 2 * M, 4): d.text((M, y), ln, font=sf, fill=DIM); y += 48
    acts = (v.get("actors") or [])[:3]; base = b.get("actors") or []
    mv = rows(b, lang)
    if mv and y < H - 380:   # Signal Point rule: what it means for you comes first; arrow = direction, colour = good/bad for the reader
        y += 34; d.text((M, y), L[lang]["mean"], font=F("SemiBold", 30), fill=MUTE)
        kx, kf = W - M, F("Regular", 24)
        for t, c in reversed([(("bueno" if lang == "es" else "good"), UP), (("malo" if lang == "es" else "bad"), DOWN), (("depende" if lang == "es" else "depends"), MUTE)]):
            kx -= d.textlength(t, font=kf); d.text((kx, y + 6), t, font=kf, fill=c); kx -= 22
        y += 52
        for dr, label, _why, g in mv[:3]:
            col = UP if g > 0 and dr != 2 else DOWN if g < 0 and dr != 2 else MUTE
            d.text((M, y), "↕" if dr == 2 else "↑" if dr > 0 else "↓" if dr < 0 else "=", font=F("Bold", 34), fill=col)
            name = wrap(d, label, F("SemiBold", 34), W - 2 * M - 52, 1)
            d.text((M + 52, y - 2), name[0] if name else "", font=F("SemiBold", 34), fill=INK); y += 56
            if y > H - 260: break
        acts = []
    if acts and y < H - 380:
        y += 34; d.text((M, y), L[lang]["who"], font=F("SemiBold", 30), fill=MUTE); y += 52
        for i, a in enumerate(acts):
            imp = (base[i].get("impact") if i < len(base) else a.get("impact")) or "undetermined"
            col = UP if imp == "favorable" else DOWN if imp == "adverse" else MUTE
            d.text((M, y), L[lang]["imp"].get(imp, "○"), font=F("Bold", 32), fill=col)
            name = wrap(d, a.get("name", ""), F("SemiBold", 34), W - 2 * M - 52, 1)
            d.text((M + 52, y - 2), name[0] if name else "", font=F("SemiBold", 34), fill=INK); y += 56
            if y > H - 260: break
    d.line([(M, H - 170), (W - M, H - 170)], fill=(40, 44, 54), width=2)
    src = L[lang]["src"] + (b.get("source") or {}).get("name", "")
    d.text((M, H - 140), src, font=F("Regular", 28), fill=MUTE)
    d.text((M, H - 98), L[lang]["not"] + " · signalpoint", font=F("Regular", 26), fill=MUTE)
    return im

BASE = "https://signalpointnews.com/"
def moves(b): return [m for m in ((b.get("meaning") or {}).get("moves") or []) if isinstance(m, dict) and m.get("es") and m.get("en")][:4]
# "What it means for you" exactly as the site and the morning email show it: the site's own rules first (index.html, copied to
# supabase/functions/digest/meaning.js by tools/sync_meaning.mjs), then the robot's rows, then the rule by topic (Dec 17:
# the robot's own rows had said "dollar up" on a day the dollar fell, and "CDT" in a US story). No model calls.
ROWS = {}
def site_rows(briefs):
    js = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "supabase", "functions", "digest", "meaning.js")
    code = ("import {makeMeaning} from " + json.dumps("file://" + os.path.abspath(js)) + ";const M=makeMeaning();let d='';"
            "process.stdin.on('data',c=>d+=c).on('end',()=>{const o={};for(const b of JSON.parse(d))"
            "o[b.id]={es:M.rows(b,'es','co'),en:M.rows(b,'en','us')};process.stdout.write(JSON.stringify(o))})")
    try:
        r = subprocess.run(["node", "--input-type=module", "-e", code], input=json.dumps(briefs), capture_output=True, text=True, timeout=60)
        ROWS.update(json.loads(r.stdout) if r.returncode == 0 else {})
        if r.returncode: print("site rules unavailable, using the robot's rows:", r.stderr[:200])
    except Exception as e: print("site rules unavailable, using the robot's rows:", repr(e)[:200])
def rows(b, lang):
    if b.get("id") in ROWS: return [x for x in ROWS[b["id"]][lang] if x and x[1]][:4]
    return [[int(m.get("dir") or 0), m[lang], "", int(m.get("good") or 0)] for m in moves(b)]
def link(b, lang, de): return BASE + ("en/" if lang == "en" else "") + "brief/" + b["id"] + "/?de=" + de
def mean_lines(b, lang):
    out = []
    es = lang == "es"
    for dr, label, _why, g in rows(b, lang)[:3]:
        if dr == 2: tag = "puede subir o bajar" if es else "can go up or down"
        elif g > 0: tag = "bueno para ti" if es else "good for you"
        elif g < 0: tag = ("sigue igual, no te ayuda" if es else "stays the same, no help to you") if dr == 0 else ("malo para ti" if es else "bad for you")
        elif dr == 0: tag = "suele quedarse igual" if es else "tends to hold"
        else: tag = "depende de tu caso" if es else "depends on your case"
        out.append(("↕ " if dr == 2 else "↑ " if dr > 0 else "↓ " if dr < 0 else "= ") + label + " (" + tag + ")")
    return out
def caption(b, lang):
    v = b if lang == "en" else {**b, **(b.get("es") or {})}
    tags = "#markets #investing #economy" if lang == "en" else "#mercados #inversión #economía #Colombia"
    note = "Not investment advice." if lang == "en" else "No es asesoría de inversión."
    ml = mean_lines(b, lang)
    mean = ("\n\n" + L[lang]["mean"] + ":\n" + "\n".join(ml)) if ml else ""
    more = ("Full story, with its source: " if lang == "en" else "La noticia completa, con su fuente: ") + link(b, lang, "ig")
    return f"{v['title']}\n\n{first_sentence(v.get('summary',''))}{mean}\n\n{more}\n\n{note} {tags}"
def kit(b):
    """One ready-to-send kit per day, in Spanish, for the founder to publish by hand: WhatsApp, Instagram and a post for groups."""
    v = {**b, **(b.get("es") or {})}; ml = mean_lines(b, "es")
    mean = ("\n\nQué significa para ti:\n" + "\n".join(ml)) if ml else ""
    wa = f"{v['title']}{mean}\n\nLa noticia completa, en palabras simples y con su fuente: {link(b, 'es', 'wa')}"
    grp = (f"Les comparto esto por si a alguien le sirve.\n\n{v['title']}{mean}\n\n"
           f"Está explicado completo aquí, con su fuente: {link(b, 'es', 'grupo')}\n(No es asesoría de inversión.)")
    return (f"# Kit del día · {b['eventDate']}\n\nNoticia elegida: {v['title']}\nImagen: {b['id'][:60]}-es.png\n\n"
            f"## WhatsApp (estado o canal)\n\n{wa}\n\n## Instagram (texto para la imagen)\n\n{caption(b, 'es')}\n\n"
            f"## Grupos de finanzas personales (solo donde las reglas del grupo lo permitan)\n\n{grp}\n")
def pick(briefs):
    """The story for the kit: one with 'what it means', Colombia first, official sources (A) before press."""
    return sorted(briefs, key=lambda b: (not rows(b, "es"), "colombia" not in str(b.get("region", "")).lower(), b.get("evidence", "C")))[0] if briefs else None

def main():
    live = json.load(open(os.path.join(OUT, "live", "briefs-live.json")))
    site_rows([b for b in live.get("briefs", []) if isinstance(b, dict) and b.get("id")])
    cutoff = (datetime.now(timezone.utc) - timedelta(days=2)).date().isoformat()
    done = 0
    sk = os.path.join(OUT, "social", "skip.json"); skip = set(json.load(open(sk))) if os.path.exists(sk) else set()
    for b in live.get("briefs", []):
        if b.get("eventDate", "") < cutoff or b["id"] in set(live.get("retracted") or []) or b["id"] in skip: continue
        folder = os.path.join(OUT, "social", b["eventDate"]); os.makedirs(folder, exist_ok=True)
        caps = os.path.join(folder, "captions.md")
        for lang in ("es", "en"):
            p = os.path.join(folder, f"{b['id'][:60]}-{lang}.png")
            if os.path.exists(p): continue
            card(b, lang).save(p, optimize=True); done += 1
            with open(caps, "a", encoding="utf-8") as f: f.write(f"## {os.path.basename(p)}\n\n{caption(b, lang)}\n\n")
    today = [b for b in live.get("briefs", []) if b.get("eventDate", "") >= cutoff and b["id"] not in set(live.get("retracted") or []) and b["id"] not in skip]
    # One kit per day in TODAY's folder (Bogotá date), with a story no earlier kit used. Until Dec 17 it went to the story's own
    # date, so a day whose best story was from the day before got no kit (Dec 16).
    day = (datetime.now(timezone.utc) - timedelta(hours=5)).date().isoformat()
    kj = os.path.join(OUT, "social", "kits.json"); used = json.load(open(kj)) if os.path.exists(kj) else {}
    kp = os.path.join(OUT, "social", day, "kit.md")
    top = pick([b for b in today if b["id"] not in set(used.values())])
    if top and not os.path.exists(kp):   # written once so the founder's copy does not change under them
        os.makedirs(os.path.dirname(kp), exist_ok=True)
        with open(kp, "w", encoding="utf-8") as f: f.write(kit(top))
        used[day] = top["id"]; json.dump(used, open(kj, "w"), indent=1)
    print("cards", done)

if __name__ == "__main__": main()
