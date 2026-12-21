"""Build the public calendar feeds a reader subscribes to once (Google Calendar, iPhone, Outlook):
calendario-co.ics (Colombia, in Spanish), calendario-us.ics (United States, in English) and calendario.ics (both, in Spanish).

The dates are the same ones the site's Calendar shows (index.html: S19T, s19Topic, s19Own, s19Approx, s19Rank, aEvents),
ported here so the feed and the page agree. Only dates with an exact day are kept: no month-end placeholders, no past
dates, nothing already resolved, nothing more than 60 days away. Each event carries what to watch that day and the source
link, plus two reminders: 9 a.m. the day before and 8 a.m. the same day (the reader's own time zone).

Standard library only. No AI calls, no personal data.

Usage:
  python3 tools/build_ics.py OUT_DIR --briefs briefs-live.json [--site index.html] [--today YYYY-MM-DD]
  python3 tools/build_ics.py --selftest
"""
import argparse, hashlib, json, os, re, sys
from datetime import date, datetime, timedelta, timezone

SITE = "https://signalpointnews.com/"
FEED_BASE = "https://raw.githubusercontent.com/martinfgaleano-crypto/signalpoint/data/"
HORIZON = 60   # days ahead, as on the site

# ---------- The site's calendar rules (index.html, S19*), ported as-is ----------
S19M = "(?:(?:January|February|March|April|May|June|July|August|September|October|November|December|(?:first|second|third|fourth)-quarter|Q[1-4]|20\\d\\d|annual|preliminary|final) )*"
S19US = "(?:the )?(?:US|U\\.S\\.|United States) " + S19M
S19CO = "(?:Colombia|Colombian|Colombia's) " + S19M
S19OUT = "(?:release|report|data|figures?|publication|comes? out|is (?:published|released))\\b"
S19MON = "(?:January|February|March|April|May|June|July|August|September|October|November|December)"
S19DUE = ",? due " + S19MON + " \\d{1,2}(?:, 20\\d\\d)?\\.?$"
S19MTG = " at its (?:next |(?:" + S19MON + " (?:\\d{1,2}(?:-\\d{1,2})? )?))?(?:meeting|decision)\\b"
S19END = ("(?=\\.?$|" + S19DUE + "| on " + S19MON + " \\d|" + S19MTG + "| at [\\d.]+%(?: in " + S19MON + "\\b| on " + S19MON + " \\d|" + S19MTG + ")"
          "| (?:shows?|comes (?:in|out)|versus|below|above)\\b| (?:scheduled|expected) (?:for|on) " + S19MON +
          "| (?:in|for) (?:the (?:first|second|third|fourth) quarter|Q[1-4]|20\\d\\d|" + S19MON + "(?: 20\\d\\d)?)(?:\\.?$|" + S19DUE + "| on " + S19MON + " \\d))")


def s19rx(parts):
    return re.compile("^(?:" + "|".join(parts) + ")" + S19END, re.I)


# Each topic: id, country, official source, title (en, es) and why it matters (en, es), word for word from the site.
S19T = [
    dict(id="usury", cc="co", undated=1, re=s19rx(["Next usury rate certified by the Superintendencia Financiera(?: for each credit modality)?"]),
         t=("Next usury rate", "Próxima tasa de usura"),
         w=("The usury rate is the legal ceiling on interest. If you have a credit card or a consumer loan, it is the most they can charge you that month.",
            "La tasa de usura es el techo legal de los intereses. Si tienes tarjeta de crédito o crédito de consumo, es lo máximo que te pueden cobrar ese mes.")),
    dict(id="colombia", cc="co", one=1, auth=re.compile(r"banrep\.gov\.co"),
         re=s19rx(["(?:Banco de la República|BanRep)(?:'s)?(?: Board)?(?:'s)? (?:(?:policy |interest )?rate decision|decides (?:its|the) (?:policy |interest )?rate|(?:changes|raises|cuts|lowers|keeps|holds|maintains) (?:its|the) (?:[\\d.]+% )?(?:policy |interest )?rate)\\b"]),
         t=("Banco de la República decides its interest rate", "El Banco de la República decide su tasa de interés"),
         w=("That rate influences what a loan charges you and what a CDT pays you.", "Esa tasa influye en lo que te cobra un crédito y en lo que te paga un CDT.")),
    dict(id="cocpi", cc="co", one=1, auth=re.compile(r"dane\.gov\.co"),
         re=s19rx(["DANE (?:publishes|releases|reports) " + S19M + "(?:CPI|IPC|inflation)\\b", S19CO + "(?:CPI|IPC|inflation) " + S19OUT]),
         t=("Colombia inflation (IPC)", "Inflación de Colombia (IPC)"),
         w=("It says how much groceries, rent and bills went up. Many rents can rise each year by up to that year's figure.",
            "Dice cuánto subieron el mercado, el arriendo y los servicios. Por ley, el arriendo de vivienda puede subir cada año hasta la inflación del año anterior.")),
    dict(id="cogdp", cc="co", one=1, auth=re.compile(r"dane\.gov\.co"),
         re=s19rx(["DANE (?:publishes|releases|reports) " + S19M + "GDP\\b", S19CO + "GDP " + S19OUT]),
         t=("Colombia's economic growth (GDP)", "Crecimiento de la economía de Colombia (PIB)"),
         w=("It says whether the economy grew, which has to do with jobs and business. Rates, the dollar and Colombian stocks tend to react.",
            "Dice si la economía creció, y eso tiene que ver con el empleo y los negocios. Las tasas, el dólar y la bolsa colombiana suelen reaccionar.")),
    dict(id="cojobs", cc="co", one=1, auth=re.compile(r"dane\.gov\.co"),
         re=s19rx(["DANE (?:publishes|releases|reports) " + S19M + "(?:unemployment|labor market) (?:figures?|data|report)\\b", S19CO + "(?:unemployment|labor market) " + S19OUT]),
         t=("Colombia unemployment", "Desempleo en Colombia"),
         w=("It says how many people are looking for work and cannot find it. It moves wage talks and what the Banco de la República weighs.",
            "Dice cuánta gente busca trabajo y no lo encuentra. Pesa en los salarios y en lo que mira el Banco de la República.")),
    dict(id="jobs", cc="us", one=1, auth=re.compile(r"bls\.gov"),
         re=s19rx([S19US + "(?:jobs|employment|nonfarm payrolls) report\\b", "BLS (?:publishes|releases) (?:the )?" + S19M + "(?:jobs|employment) report\\b"]),
         ex=re.compile("^US " + S19MON + " jobs report, forecast at [\\d,]+ new jobs with unemployment at [\\d.]+%$"),
         t=("US jobs report", "Informe de empleo de EE. UU."),
         w=("How many jobs the US added. If you work or are looking for a job, it shows how the job market is doing, and the Fed watches it to set rates.",
            "Cuántos empleos se crearon en EE. UU. Si trabajas o buscas trabajo, muestra cómo va el empleo, y la Fed lo mira para fijar las tasas.")),
    dict(id="fed", cc="us", one=1, auth=re.compile(r"federalreserve\.gov"),
         re=s19rx(["(?:The )?(?:Fed|Federal Reserve|FOMC)(?:'s)? (?:(?:interest |policy )?rate decision|(?:raises|cuts|lowers|keeps|holds) (?:interest rates|rates|the federal funds (?:target range|rate)))\\b"]),
         ex=re.compile(r"^(Federal Reserve decision at its next meeting, expected to be a [a-z-]+ rate (increase|cut)$|Outcome of the Fed's (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? \d{1,2}(?:-\d{1,2})? policy meeting, where the market is fully pricing in a [a-z-]+ (hike|cut)$)"),
         t=("The US central bank (the Fed) decides interest rates", "El banco central de EE. UU. (la Fed) decide las tasas de interés"),
         w=("It sets the rate that moves what credit cards and variable-rate loans charge in the US. Stocks and the dollar often react within minutes.",
            "Fija la tasa que mueve lo que cobran las tarjetas de crédito y los préstamos de tasa variable en EE. UU. Las acciones y el dólar suelen reaccionar en minutos.")),
    dict(id="usgdp", cc="us", one=1, auth=re.compile(r"bea\.gov"),
         re=s19rx(["BEA(?:'s| publishes| releases) " + S19M + "GDP(?: release| report| estimate)?", S19US + "GDP " + S19OUT]),
         t=("US economic growth (GDP)", "Crecimiento de la economía de EE. UU. (PIB)"),
         w=("It says whether the US economy grew. Jobs, rates and stocks tend to react, and so does the dollar in Colombia.",
            "Dice si la economía de EE. UU. creció. El empleo, las tasas y las acciones suelen reaccionar, y también el dólar en Colombia.")),
    dict(id="pce", cc="us", one=1, auth=re.compile(r"bea\.gov"),
         re=s19rx(["BEA(?:'s| publishes| releases) " + S19M + "Personal Income and Outlays(?: release| report)?", S19US + "PCE (?:inflation |price index )?" + S19OUT]),
         t=("US inflation, the PCE measure", "Inflación de EE. UU., medida PCE"),
         w=("PCE is the price measure the Fed uses for its 2% goal. A figure above what was expected tends to push loan rates up; below, the opposite.",
            "El PCE es la medida de precios que usa la Fed para su meta de 2%. Un dato por encima de lo esperado tiende a subir las tasas de los préstamos; por debajo, lo contrario.")),
    dict(id="inflation", cc="us", one=1, auth=re.compile(r"bls\.gov"),
         re=s19rx([S19US + "(?:CPI|consumer price index|consumer inflation) " + S19OUT, "BLS (?:publishes|releases) " + S19M + "CPI\\b"]),
         t=("US consumer inflation (CPI)", "Inflación al consumidor de EE. UU. (CPI)"),
         w=("CPI = consumer price index: how much food, rent and gas went up in the US. A figure above what was expected tends to push loan rates up; below, the opposite.",
            "CPI = índice de precios al consumidor: cuánto subieron la comida, la renta y la gasolina en EE. UU. Un dato por encima de lo esperado tiende a subir las tasas de los préstamos; por debajo, lo contrario.")),
]

S19FOR = re.compile(r"euro ?zone|euro area|\bECB\b|Europe|\bEU\b|France|French|German|Spain|Spanish|Ital(y|ian)|Portug|Greece|Poland|Polish|Ireland|Netherlands|Dutch|\bUK\b|U\.K\.|Brit(ain|ish)|Bank of England|\bBOE\b|\bONS\b|Japan|\bBOJ\b|Tokyo|China|Chinese|Canad|Mexic|Banxico|Brazil|Copom|Chile|Peru|Argentin|Ecuador|Venezuel|Panam|India|Indonesia|Australia|\bRBA\b|New Zealand|Swiss|Switzerland|\bSNB\b|Swed|Norw|Denmark|Turk|Russia|Ukrain|Korea|Taiwan|Israel|Saudi|South Africa|Nigeria|Egypt|Global|worldwide|G7|G20|OPEC|\bIMF\b|World Bank|OECD", re.I)
S19NO = re.compile(r"^(?!.*(?:jobs report|\bBLS\b)).*(?:employment|payrolls) report,? due\b|JOLTS|job openings|minutes|\bADP\b|nowcast|Cleveland|published by|by department|reserve balances|stablecoin|capital|\brule\b|forecasts? (by|from|for|revised)|expectations|survey|speech|speaks|comments?\b|reaction|revis|preview|poll\b|compared? (with|to) (the )?(US|U\.S\.|Colombia)|\band\b[^,.]*\b(CPI|IPC|PPI|GDP|inflation|meeting|decision|sales|survey|jobs)\b", re.I)
CALSAME = [(re.compile(r"FOMC minutes", re.I), "fomc-minutes"), (re.compile(r"Nvidia reports fiscal Q3 2027 results", re.I), "nvda-q3")]
US_RX = re.compile(r"\b(US|USA|BLS|BEA|Fed|FOMC)\b(?!\$)|U\.S\.|United States|Federal Reserve")
CO_RX = re.compile(r"Colombia|\bDANE\b|Banco de la Rep|BanRep|Superintendencia Financiera", re.I)
MON3 = "JanFebMarAprMayJunJulAugSepOctNovDec"


def cal_topic(t):
    for rx, k in CALSAME:
        if rx.search(t): return k
    return ""


def ccs(b):
    out = []
    for x in str(b.get("region") or "").split("/"):
        x = x.strip()
        k = "co" if x == "Colombia" else "us" if re.match(r"^(US|U\.S\.|USA|United States)$", x) else "ot"
        if k not in out: out.append(k)
    return out


def status(w):
    v = w.get("status")
    return "observed" if v == "confirmed" else "not_observed" if v == "refuted" else v if v in ("observed", "not_observed", "inconclusive") else "open"


def other_day(c):
    """True when the text names a calendar day other than the due date: such a point covers more than that day."""
    d = c["w"].get("due")
    if not d: return False
    n = date.fromisoformat(d)
    for m in re.finditer(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? (\d{1,2})(?:\s*(?:-|–|and|to)\s*(\d{1,2}))?(?!\d)", c["en"]):
        if MON3.index(m.group(1)) // 3 != n.month - 1 or (int(m.group(2)) != n.day and (m.group(3) is None or int(m.group(3)) != n.day)):
            return True
    return False


def topic_of(c):
    t = c["en"].strip()
    us, co = bool(US_RX.search(t)), bool(CO_RX.search(t))
    if S19FOR.search(t) or S19NO.search(t) or (us and co) or other_day(c): return None
    for x in S19T:
        if (c["w"].get("due") or x.get("undated")) and (x["re"].search(t) or (x.get("ex") and x["ex"].search(t))):
            return x
    return None


def approx(c):
    """A due date is only a placeholder when the story says so, or when it is a month end the text never names."""
    d = c["w"].get("due")
    if not d: return False
    x = c["en"] + " " + (c["note_en"] or "")
    if re.search(r"date is approximate|by month end|due in [A-Z][a-z]+\b(?! \d)|end of 20\d\d|first (quarter|two months) of", x, re.I): return True
    n = date.fromisoformat(d)
    return (n + timedelta(days=1)).day == 1 and not re.search(r"\b" + str(n.day) + r"\b", x)


def rank(c, t):
    """4 = the agency's own calendar, read by the robot; 3 = the story reads the authority's own page; 2 = it cites the authority's calendar; 1 = press; 0 = placeholder date."""
    if c["b"].get("official"): return 4   # read by the robot straight from the agency's own calendar (tools/fetch_calendar.py)
    if approx(c): return 0
    if t and t.get("auth") and t["auth"].search((c["b"].get("source") or {}).get("url") or ""): return 3
    return 2 if re.search(r"calendar schedules|report page lists", c["note_en"] or "") else 1


def valid_day(s):
    try: return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", s or "")) and date.fromisoformat(s) is not None
    except ValueError: return False


def checkpoints(briefs):
    out = []
    for b in briefs:
        es = (b.get("es") or {}).get("watch") or []
        for i, w in enumerate(b.get("watch") or []):
            if not isinstance(w, dict) or not isinstance(w.get("text"), str): continue
            e = es[i] if i < len(es) and isinstance(es[i], dict) else {}
            out.append({"b": b, "w": w, "en": w["text"], "note_en": w.get("note") or "", "es": e.get("text") or w["text"]})
    return out


def events(briefs, today):
    """The site's aEvents(), keeping what its Calendar lists as confirmed: a fixed topic with an exact, future day."""
    g, order = {}, []
    for c in checkpoints(briefs):
        due = c["w"].get("due") or ""
        if status(c["w"]) != "open" or c["b"].get("private") or not valid_day(due): continue
        dd = (date.fromisoformat(due) - today).days
        if dd > HORIZON: continue
        t = topic_of(c)
        # Points outside the site's fixed topics show on the site under "Fechas por confirmar": they stay out of the feed.
        if not t: continue
        key = due + "|" + t["id"]
        if key not in g:
            g[key] = {"due": due, "topic": t, "cc": [t["cc"]], "items": [], "alt": []}
            order.append(g[key])
        g[key]["items"].append(c)
    for e in order:
        e["rank"] = max(rank(c, e["topic"]) for c in e["items"])
        e["approx"] = e["rank"] == 0
    # Same release with dates up to three days apart: keep one (official source first, then the most repeated).
    for i, e in enumerate(s := sorted(order, key=lambda e: (-e["rank"], -len(e["items"])))):
        if e.get("gone") or not e["topic"] or not e["topic"].get("one"): continue
        for o in s[i + 1:]:
            if not o.get("gone") and o["topic"] is e["topic"] and abs((date.fromisoformat(o["due"]) - date.fromisoformat(e["due"])).days) <= 3:
                o["gone"] = True; e["alt"].append(o["due"]); e["items"] += o["items"]
    out = []
    for e in order:
        if e.get("gone") or e["approx"] or date.fromisoformat(e["due"]) < today: continue
        e["items"].sort(key=lambda c: -rank(c, e["topic"]))
        seen, items = set(), []
        for c in e["items"]:
            x = cal_topic(c["en"]) or c["en"].lower().strip()
            if x in seen: continue
            seen.add(x); items.append(c)
        e["items"] = items
        out.append(e)
    return sorted(out, key=lambda e: (e["due"], uid(e)))


def uid(e):
    """Stable across nights: the same day and subject always give the same UID, so calendars update instead of duplicating."""
    k = e["topic"]["id"]
    return e["due"].replace("-", "") + "-" + hashlib.sha1(k.encode()).hexdigest()[:12] + "@signalpoint"


# ---------- RFC 5545 writing ----------
def esc(t):
    return str(t or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")


def fold(line):
    """Lines longer than 75 octets are split, never inside a UTF-8 character; each continuation starts with one space."""
    out, cur, n = [], "", 0
    for ch in line:
        w = len(ch.encode("utf-8"))
        if n + w > 75:
            out.append(cur); cur, n = " ", 1
        cur += ch; n += w
    out.append(cur)
    return "\r\n".join(out)


L10N = {
    "es": dict(name={"co": "Signal Point · Colombia", "us": "Signal Point · Estados Unidos", "all": "Signal Point · Fechas clave"},
               cal="Fechas clave de economía con aviso el día antes y el mismo día. Salen de las noticias de Signal Point. No es tiempo real ni asesoría de inversión.",
               watch="Qué vigilar ese día (por comprobar; todavía no son hechos):", src="Fuente: ", press="Fecha anotada en una noticia de Signal Point, sin comprobar en un calendario oficial.",
               official="Fecha de la fuente oficial, citada en nuestra noticia.", alt="Otra de nuestras noticias anota {} para esto.", more="Más en Signal Point: ",
               note="Las fechas pueden cambiar. No es una recomendación de compra o venta.", eve="Mañana: ", day="Hoy: "),
    "en": dict(name={"us": "Signal Point · United States"},
               cal="Key economic dates, with a reminder the day before and on the day. Taken from Signal Point's stories. Not real time, not investment advice.",
               watch="What to watch that day (to be checked; not facts yet):", src="Source: ", press="Date noted in a Signal Point story, not checked against an official calendar.",
               official="Date from the official source, as cited in our story.", alt="Another of our stories notes {} for this.", more="More on Signal Point: ",
               note="Dates can change. This is not advice to buy or sell.", eve="Tomorrow: ", day="Today: "),
}


def vevent(e, lang, stamp):
    s = L10N[lang]
    li = 1 if lang == "es" else 0
    first = e["items"][0]
    title, why = e["topic"]["t"][li], e["topic"]["w"][li]
    src = first["b"].get("source") or {}
    url = src.get("url") if re.match(r"^https://", str(src.get("url") or "")) else ""
    lines = [why, "", s["watch"]]
    lines += ["- " + (c["es"] if lang == "es" else c["en"]) for c in e["items"][:3]]
    lines += ["", s["official"] if e["rank"] >= 2 else s["press"]]
    if e["alt"]: lines.append(s["alt"].format(", ".join(e["alt"])))
    lines.append(s["src"] + (src.get("name") or "") + (" — " + url if url else ""))
    lines += ["", s["note"], s["more"] + SITE + "#checkpoints"]
    d = date.fromisoformat(e["due"])
    out = ["BEGIN:VEVENT", "UID:" + uid(e), "DTSTAMP:" + stamp,
           "DTSTART;VALUE=DATE:" + d.strftime("%Y%m%d"), "DTEND;VALUE=DATE:" + (d + timedelta(days=1)).strftime("%Y%m%d"),
           "SUMMARY:" + esc(title), "DESCRIPTION:" + esc("\n".join(lines))]
    if url: out.append("URL:" + url)
    out += ["TRANSP:TRANSPARENT", "CATEGORIES:" + ("Colombia" if "co" in e["cc"] else "US"),
            # All-day events start at local midnight: -PT15H is 9 a.m. the day before, PT8H is 8 a.m. that day.
            "BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + esc(s["eve"] + title), "TRIGGER:-PT15H", "END:VALARM",
            "BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + esc(s["day"] + title), "TRIGGER:PT8H", "END:VALARM",
            "END:VEVENT"]
    return out


def calendar(evs, scope, lang, stamp):
    s = L10N[lang]
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Signal Point//Calendario//" + lang.upper(), "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
           "NAME:" + esc(s["name"][scope]), "X-WR-CALNAME:" + esc(s["name"][scope]), "DESCRIPTION:" + esc(s["cal"]), "X-WR-CALDESC:" + esc(s["cal"]),
           "URL:" + SITE + "#checkpoints", "REFRESH-INTERVAL;VALUE=DURATION:PT12H", "X-PUBLISHED-TTL:PT12H"]
    pick = [e for e in evs if scope == "all" or scope in e["cc"]]
    if not pick:   # RFC 5545 asks for at least one component: an unused time zone keeps an empty calendar valid.
        out += ["BEGIN:VTIMEZONE", "TZID:America/Bogota", "BEGIN:STANDARD", "DTSTART:19700101T000000", "TZOFFSETFROM:-0500",
                "TZOFFSETTO:-0500", "TZNAME:-05", "END:STANDARD", "END:VTIMEZONE"]
    for e in pick: out += vevent(e, lang, stamp)
    out.append("END:VCALENDAR")
    return "\r\n".join(fold(l) for l in out) + "\r\n", len(pick)


FEEDS = [("calendario-co.ics", "co", "es"), ("calendario-us.ics", "us", "en"), ("calendario.ics", "all", "es")]


def load_briefs(live_path, site_path):
    """Same briefs as the site: the ones embedded in index.html, then the robot's live ones not already there, minus retractions."""
    briefs, ret = [], []
    if site_path and os.path.exists(site_path):
        m = re.search(r"window\.SP_STATIC=(\{.*?\});?</script>", open(site_path, encoding="utf-8").read(), re.S)
        if m: briefs = [b for b in json.loads(m.group(1)).get("briefs", []) if isinstance(b, dict)]
    if live_path and os.path.exists(live_path):
        j = json.load(open(live_path, encoding="utf-8"))
        ret = j.get("retracted") or []
        have = {b.get("id") for b in briefs} | {(b.get("source") or {}).get("url") for b in briefs}
        for b in (j.get("briefs") or [])[:40]:
            if isinstance(b, dict) and isinstance(b.get("id"), str) and b["id"] not in have and (b.get("source") or {}).get("url") not in have:
                briefs.append(b)
    return [b for b in briefs if b.get("id") not in ret]


def official_briefs(path):
    """Dates the robot read from the agencies' own calendars (calendar-official.json), shaped like story follow-ups."""
    if not path or not os.path.exists(path): return []
    try: evs = json.load(open(path, encoding="utf-8")).get("events") or []
    except Exception: return []
    out = []
    for e in evs:
        if not (isinstance(e, dict) and valid_day(e.get("due")) and isinstance(e.get("en"), str)): continue
        out.append({"id": e.get("id") or "official", "official": True, "region": "Colombia" if e.get("cc") == "co" else "US",
                    "source": e.get("source") or {}, "watch": [{"text": e["en"], "due": e["due"], "status": "open", "note": "official calendar"}],
                    "es": {"watch": [{"text": e.get("es") or e["en"]}]}})
    return out


def build(out_dir, briefs, today, now=None):
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    evs = events(briefs, today)
    os.makedirs(out_dir, exist_ok=True)
    counts = {}
    for name, scope, lang in FEEDS:
        txt, n = calendar(evs, scope, lang, stamp)
        problems = check(txt)
        if problems: raise SystemExit(name + ": " + "; ".join(problems))
        with open(os.path.join(out_dir, name), "w", encoding="utf-8", newline="") as f: f.write(txt)
        counts[name] = n
    return counts, evs


# ---------- Format check, used on every build and by --selftest ----------
def unfold(txt):
    return re.sub(r"\r\n[ \t]", "", txt).split("\r\n")


def check(txt):
    p = []
    if not txt.endswith("\r\n"): p.append("does not end with CRLF")
    if re.search(r"(?<!\r)\n", txt) or re.search(r"\r(?!\n)", txt): p.append("bare LF or CR")
    for l in txt.split("\r\n"):
        if len(l.encode("utf-8")) > 75: p.append("line over 75 octets: " + l[:30]); break
    lines = [l for l in unfold(txt) if l]
    stack = []
    for l in lines:
        if ":" not in l: p.append("line without a colon: " + l[:30]); continue
        if l.startswith("BEGIN:"): stack.append(l[6:])
        elif l.startswith("END:"):
            if not stack or stack.pop() != l[4:]: p.append("BEGIN/END mismatch at " + l)
    if stack: p.append("unclosed " + ",".join(stack))
    if lines[:1] != ["BEGIN:VCALENDAR"]: p.append("does not start with BEGIN:VCALENDAR")
    uids = [l[4:] for l in lines if l.startswith("UID:")]
    if len(uids) != len(set(uids)): p.append("repeated UID")
    for blk in re.findall(r"BEGIN:VEVENT\r\n(.*?)END:VEVENT", "\r\n".join(lines), re.S):
        ls = blk.split("\r\n")
        for need in ("UID:", "DTSTAMP:", "DTSTART;VALUE=DATE:", "SUMMARY:"):
            if not any(x.startswith(need) for x in ls): p.append("event without " + need)
        if sorted(x for x in ls if x.startswith("TRIGGER:")) != ["TRIGGER:-PT15H", "TRIGGER:PT8H"]: p.append("event without its two alarms")
        for x in ls:
            if x.startswith(("SUMMARY:", "DESCRIPTION:")):
                v = x.split(":", 1)[1]
                if re.search(r"(?<!\\)(?:\\\\)*[;,]", v.replace("\\\\", "")): p.append("unescaped ; or , in " + x[:30])
    return p


def selftest():
    T = date(2026, 12, 10)
    long_es = "Decisión del Banco de la República; la tasa sigue en 12,25 %, y \"el mercado\" espera cambios\\ajustes\nsegunda línea con ñ, tildes y emoji 📅 para probar el plegado de líneas largas de más de setenta y cinco octetos"
    def brief(i, region, url, watch, es=None):
        return {"id": f"2026-12-0{i}-x{i}", "region": region, "source": {"name": f"Fuente {i}, S.A.", "url": url},
                "watch": watch, "es": {"watch": es or [{"text": w["text"]} for w in watch]}}
    B = [
        brief(1, "Colombia", "https://www.banrep.gov.co/es/noticias/x",
              [{"text": "Banco de la República rate decision", "due": "2026-12-18", "status": "open", "note": "Check the statement."},
               {"text": "Government, employers and unions set the 2027 minimum wage increase", "due": "2026-12-31", "status": "open", "note": "Check it."},       # month end, never named: placeholder
               {"text": "Presentation of increase proposals by employers and workers, and first deadline for an agreement", "due": "2026-12-15", "status": "open", "note": ""}],   # no fixed topic: "por confirmar" on the site
              [{"text": long_es}, {"text": "Salario mínimo"}, {"text": "Propuestas y primer plazo para un acuerdo"}]),
        brief(2, "US", "https://www.pbs.org/x",
              [{"text": "FOMC rate decision and quarterly projections", "due": "2027-01-27", "status": "open", "note": ""},                                       # 'and ... decision' → not a topic
               {"text": "The Fed's rate decision", "due": "2027-01-27", "status": "open", "note": "Check the Fed's statement."},
               {"text": "The Fed's rate decision", "due": "2026-12-09", "status": "open", "note": ""},                                                           # past
               {"text": "The Fed's rate decision", "due": "2026-12-20", "status": "observed", "note": ""},                                                       # resolved
               {"text": "US CPI report", "due": "2027-03-30", "status": "open", "note": ""}]),                                                                   # beyond 60 days
        brief(3, "Japan", "https://x.jp", [{"text": "BOJ policy decision at its Dec. 18 meeting", "due": "2026-12-18", "status": "open", "note": ""}]),            # foreign
        brief(4, "US", "https://www.reuters.com/y", [{"text": "Fed's rate decision", "due": "2027-01-28", "status": "open", "note": ""}]),                          # same release, 1 day apart
    ]
    evs = events(B, T)
    got = [(e["due"], e["topic"]["id"]) for e in evs]
    want = [("2026-12-18", "colombia"), ("2027-01-27", "fed")]
    assert got == want, f"events: {got}"
    fed = evs[1]
    assert fed["alt"] == ["2027-01-28"], fed["alt"]
    stamp = datetime(2026, 12, 10, 23, 40, tzinfo=timezone.utc)
    files = {}
    for name, scope, lang in FEEDS:
        txt, n = calendar(evs, scope, lang, stamp.strftime("%Y%m%dT%H%M%SZ"))
        assert not check(txt), (name, check(txt))
        files[name] = (txt, n)
    assert [files[f][1] for f, _, _ in FEEDS] == [1, 1, 2], {k: v[1] for k, v in files.items()}
    co, us, both = files["calendario-co.ics"][0], files["calendario-us.ics"][0], files["calendario.ics"][0]
    # Folding: every physical line ≤ 75 octets, continuations start with a space, and unfolding gives the text back.
    raw = co.split("\r\n")
    assert all(len(l.encode()) <= 75 for l in raw) and any(l.startswith(" ") for l in raw)
    assert "\n" not in co.replace("\r\n", "")
    desc = [l for l in unfold(co) if l.startswith("DESCRIPTION:") and "12\\,25" in l][0]
    # Escapes: backslash, semicolon, comma and newline.
    assert "República\\; la tasa sigue en 12\\,25 %\\, y \"el mercado\" espera cambios\\\\ajustes\\nsegunda línea" in desc, desc
    assert "📅" in desc   # a 4-byte character survives folding whole
    # Alarms: two per event, 9 a.m. the day before and 8 a.m. that day.
    assert both.count("BEGIN:VALARM") == 4 and both.count("TRIGGER:-PT15H") == 2 and both.count("TRIGGER:PT8H") == 2
    # Language of the country; the combined feed is in Spanish.
    assert "SUMMARY:El Banco de la República decide su tasa de interés" in unfold(co)
    assert "SUMMARY:The US central bank (the Fed) decides interest rates" in unfold(us)
    assert "SUMMARY:El banco central de EE. UU. (la Fed) decide las tasas de interés" in unfold(both)
    assert "URL:https://www.banrep.gov.co/es/noticias/x" in unfold(co)
    # UID: stable across runs and days, the same in every feed, unique within a feed.
    again = events(B, T + timedelta(days=1))
    assert [uid(e) for e in again] == [uid(e) for e in evs][:len(again)]
    u = [l for l in unfold(co) if l.startswith("UID:")]
    ub = [l for l in unfold(both) if l.startswith("UID:")]
    assert len(u) == 1 and len(ub) == len(set(ub)) == 2 and all(x in ub for x in u)
    assert re.fullmatch(r"UID:20261218-[0-9a-f]{12}@signalpoint", u[0]), u
    # An empty feed stays valid.
    empty, n = calendar([], "co", "es", "20261210T000000Z")
    assert n == 0 and not check(empty) and "BEGIN:VTIMEZONE" in empty
    # The checker catches broken files.
    assert check("BEGIN:VCALENDAR\nEND:VCALENDAR\n") and check("BEGIN:VCALENDAR\r\n" + "X:" + "a" * 80 + "\r\nEND:VCALENDAR\r\n")
    assert fold("X:" + "é" * 40).split("\r\n")[0].encode().__len__() <= 75
    print("build_ics selftest OK: folding, escapes, VALARM, UID, date rules, empty feed")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", nargs="?", default="out")
    ap.add_argument("--briefs", help="briefs-live.json from the drafts branch")
    ap.add_argument("--site", help="index.html, for the briefs embedded in the page")
    ap.add_argument("--official", help="calendar-official.json from tools/fetch_calendar.py")
    ap.add_argument("--today", help="YYYY-MM-DD (default: today in Bogotá)")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest: return selftest()
    today = date.fromisoformat(a.today) if a.today else (datetime.now(timezone.utc) - timedelta(hours=5)).date()
    briefs = load_briefs(a.briefs, a.site) + official_briefs(a.official)
    if not briefs: raise SystemExit("build_ics: no briefs found; calendars not written")
    counts, evs = build(a.out, briefs, today)
    print(f"build_ics: {len(briefs)} briefs, today {today}: " + ", ".join(f"{k} {v} events" for k, v in counts.items()))
    for e in evs: print("  ", e["due"], ",".join(e["cc"]), "rank", e["rank"], "|", e["topic"]["t"][0])


if __name__ == "__main__":
    main()
