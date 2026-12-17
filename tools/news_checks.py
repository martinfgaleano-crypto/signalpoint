"""Deterministic checks the news robot (tools/news_drafts.py) runs on every brief: duplicates, expiry, and the US Bureau of
Labor Statistics data through its official API. No model calls; standard library only.

Duplicates. Two briefs are the same story when (a) their source URLs are the same after normalising, (b) their titles share
most of their words, or (c) they cover the same indicator (payrolls, CPI or "annual inflation", PCE, GDP...) for the same country and the same
month or quarter, within a few days, or (d) on the same or next day, for the same country, they quote the same distinctive
figure (6,62 %; 3.8; 23/5) and share some words (two outlets telling one event). New drafts that duplicate a live brief are held (never published). A live brief whose
source URL is the source of a withdrawn brief, or of an older live brief, is withdrawn with a visible reason.

Expiry. Some briefs describe a moment: a market open or close, a pre-market note, a weekly index summary, a rate valid for
one named month, a preview whose every watch date has passed. When that moment is over, the brief is taken off the home page
and its own page keeps the text with a visible "expired" note and the reason (tools/build_brief_pages.py)."""
import json, re, urllib.request
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

# ---------- duplicates ----------
def norm_url(u):
    """Same page, same key: lower-case host, no tracking parameters, no trailing slash. The #fragment is kept on purpose:
    BLS items use it to tell one monthly release from the next."""
    try: p = urlsplit((u or "").strip())
    except ValueError: return (u or "").strip()
    q = urlencode([(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not k.lower().startswith(("utm_", "fbclid", "gclid"))])
    host = p.netloc.lower()
    host = host[4:] if host.startswith("www.") else host
    return urlunsplit(("https", host, p.path.rstrip("/") or "/", q, p.fragment))

STOP = set("""a an the of in on at to for and or by with from as is are was were be its it this that than vs versus says said
new us u.s. el la los las de del en y o por con para que se su sus un una al lo como más mas""".split())
def words(t):
    return {w for w in re.findall(r"[a-záéíóúñ0-9][a-záéíóúñ0-9.,%-]*", (t or "").lower()) if w not in STOP and len(w) > 1}
def nums(t): return set(re.findall(r"\d+(?:[.,]\d+)*", t or ""))
FIG = re.compile(r"\d+[.,/]\d+")
def figures(b):
    """Distinctive figures in a brief's titles: decimals and ratios (6,62 and 6.62 are the same), not plain years or counts."""
    return {f.replace(",", ".") for t in all_titles(b) for f in FIG.findall(t)}
def title_similarity(a, b):
    wa, wb = words(a), words(b)
    if not wa or not wb: return 0.0
    return len(wa & wb) / len(wa | wb)

# Indicators that are published once per period: two briefs on the same one, same country and same period are one story.
INDICATORS = [
    ("payrolls", r"payrolls?|nonfarm|jobs report|employment situation|n[oó]minas? no agr"),
    ("cpi", r"\bcpi\b|consumer price|\bipc\b|precios al consumidor"),
    ("pce", r"\bpce\b|personal income|ingreso personal"),
    ("ppi", r"\bppi\b|producer price|precios al productor"),
    ("gdp", r"\bgdp\b|\bpib\b"),
    ("fomc-minutes", r"fomc minutes|minutes of|actas? (del|de la) (fomc|fed|reserva)"),
    ("adp", r"\badp\b"),
    ("consumer-confidence", r"consumer confidence|confianza del consumidor"),
    ("retail-sales", r"retail sales|ventas minoristas"),
    ("usury", r"usury|usura"),
]
INFLATION_PRINT = re.compile(r"\b(annual|monthly|yearly|12-month) inflation|inflaci[oó]n (anual|mensual)|inflation (rate )?(rises|rose|falls|fell|hits|slows|slowed|accelerates|eases|eased) to|inflaci[oó]n (sube|subi[oó]|baja|baj[oó]|llega|lleg[oó]) a")
RATE_WORDS = re.compile(r"\brates?\b|\btasas?\b|interest|inter[eé]s|banrep|banco de la rep|\bfed\b|fomc")
MONTHS = {m: i + 1 for i, m in enumerate("january february march april may june july august september october november december".split())}
MONTHS.update({m: i + 1 for i, m in enumerate("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split())})
MONTHS["setiembre"] = 9
def month_in(t):
    for w in re.findall(r"[a-záéíóú]+", (t or "").lower()):
        if w in MONTHS: return MONTHS[w]
    return None
def period_in(t):
    t = (t or "").lower()
    q = re.search(r"\b(q[1-4])\b|\b(primer|segundo|tercer|cuarto) trimestre|\b(first|second|third|fourth) quarter", t)
    if q:
        g = q.group(1) or q.group(2) or q.group(3)
        return "q" + str({"q1": 1, "q2": 2, "q3": 3, "q4": 4, "primer": 1, "segundo": 2, "tercer": 3, "cuarto": 4,
                          "first": 1, "second": 2, "third": 3, "fourth": 4}[g])
    m = month_in(t)
    return "m%d" % m if m else ""
def country(b):
    r = (b.get("region") or "").lower()
    return "co" if "colombia" in r else "us" if r.startswith("us") else r
def topic_keys(title, region_key):
    t = (title or "").lower()
    if re.search(INDICATORS[6][1], t): hits = ["adp"]   # ADP is not the official jobs report
    else: hits = [k for k, rx in INDICATORS if re.search(rx, t)]
    # "Annual inflation rose to 6.62% in November" is the CPI release in other words (Dec 7: Portafolio and Valora both
    # drafted). A rate decision that mentions inflation is a different story, so a title about rates never takes this key.
    if "cpi" not in hits and INFLATION_PRINT.search(t) and not RATE_WORDS.search(t): hits.append("cpi")
    p = period_in(t)
    return {"%s|%s|%s" % (k, region_key, p) for k in hits}
def all_titles(b):
    es = b.get("es") if isinstance(b.get("es"), dict) else {}
    return [x for x in (b.get("title"), es.get("title")) if x]
def _days(a, b):
    try: return abs((date.fromisoformat(a[:10]) - date.fromisoformat(b[:10])).days)
    except Exception: return 99

def duplicate_of(b, others, window=4, sim=0.6):
    """Returns (other_id, why) if brief b tells the same story as one of `others` (briefs or candidates), else None.
    A candidate is {"title", "link", "date", "region"?}; a brief has id, title, es.title, source.url, eventDate, region."""
    url = norm_url((b.get("source") or {}).get("url") or b.get("link") or "")
    when = b.get("eventDate") or b.get("date") or ""
    keys = set()
    for t in all_titles(b): keys |= topic_keys(t, country(b) if b.get("region") else "*")
    for o in others:
        if o is b: continue
        oid = o.get("id") or o.get("link") or o.get("title")
        ourl = norm_url((o.get("source") or {}).get("url") or o.get("link") or "")
        if url and ourl and url == ourl: return oid, "same source URL"
        if _days(when, o.get("eventDate") or o.get("date") or "") > window: continue
        other_day = _days(when, o.get("eventDate") or o.get("date") or "") >= 1
        for ta in all_titles(b):
            for tb in all_titles(o):
                if other_day and nums(ta) != nums(tb): continue   # e.g. today's dollar open vs yesterday's: new figures, new story
                s = title_similarity(ta, tb)
                if s >= sim: return oid, "title %.0f%% the same" % (100 * s)
        if not other_day and (country(b) == country(o) or not (b.get("region") and o.get("region"))):
            common = figures(b) & figures(o)
            if common and max(title_similarity(ta, tb) for ta in all_titles(b) for tb in all_titles(o)) >= 0.2:
                return oid, "same distinctive figure (%s)" % ", ".join(sorted(common))
        okeys = set()
        for t in all_titles(o): okeys |= topic_keys(t, country(o) if o.get("region") else "*")
        for ka in keys:
            for kb in okeys:
                ia, ra, pa = ka.split("|"); ib, rb, pb = kb.split("|")
                if ia == ib and (ra == rb or "*" in (ra, rb)) and pa == pb and (pa or _days(when, o.get("eventDate") or o.get("date") or "") <= 1):
                    return oid, "same indicator and period (%s %s)" % (ia, pa or "same day")
    return None

# ---------- published before, no longer on the live list ----------
# Dec 17, 2026: Colombia's November inflation (6.62 %, published Dec 8) came back from another outlet on Dec 17 and went live
# again. The live list keeps only the newest 40 briefs and the checks above look 4 days back, so the first brief was no
# longer there to compare with. Briefs that left the live list are read from the dated run files (the same ones the brief
# pages use), and a release that comes out once a month or quarter is matched against them for 75 days.
def past_published(out_dir, skip_ids, days=75, today=None):
    """Briefs the dated run files show as published (publishedAt) in the last `days` days, minus `skip_ids` (live or withdrawn)."""
    import glob, json, os
    today = today or date.today().isoformat()
    pub, arch = set(), {}
    for p in sorted(glob.glob(os.path.join(out_dir, "*.json"))):
        n = os.path.basename(p)
        if not re.match(r"^\d{4}-\d{2}-\d{2}\.json$", n) or _days(n[:10], today) > days: continue
        try: d = json.load(open(p, encoding="utf-8"))
        except Exception: continue
        for a in d.get("audit") or []:
            if isinstance(a, dict) and a.get("publishedAt") and isinstance(a.get("id"), str): pub.add(a["id"])
        for b in d.get("briefs") or []:
            if isinstance(b, dict) and isinstance(b.get("id"), str) and b.get("title"): arch[b["id"]] = b
    return [b for i, b in arch.items() if i in pub and i not in skip_ids]
def same_release(b, past, days=75):
    """(other_id, why) if b reports the same once-a-period release (same indicator, country and month or quarter) as a brief
    published earlier, else None. Only the indicator rule: a figure alone can come back in a later story about something else."""
    when = b.get("eventDate") or b.get("date") or ""
    keys = set()
    for t in all_titles(b): keys |= topic_keys(t, country(b) if b.get("region") else "*")
    keys = {k for k in keys if k.split("|")[2]}
    if not keys: return None
    for o in past:
        if o is b or o.get("id") == b.get("id") or _days(when, o.get("eventDate") or "") > days: continue
        for t in all_titles(o):
            for kb in topic_keys(t, country(o) if o.get("region") else "*"):
                ib, rb, pb = kb.split("|")
                for ka in keys:
                    ia, ra, pa = ka.split("|")
                    if ia == ib and pa == pb and (ra == rb or "*" in (ra, rb)):
                        return o.get("id"), "same indicator and period (%s %s), published earlier" % (ia, pa)
    return None

# ---------- expiry ----------
def business_days_after(d, today):
    """Weekdays strictly after d up to and including today."""
    n, x = 0, d
    while x < today:
        x += timedelta(days=1)
        if x.weekday() < 5: n += 1
    return n
SNAPSHOT = re.compile(r"(dollar|d[oó]lar|peso|trm)\b.{0,50}\b(opens|closes|abre|cierra)\b|\b(opens|closes) at cop", re.I)
PREMARKET = re.compile(r"premercado|pre-?market|pre-?apertura|before the (open|bell)|markets await|futures (rise|fall|climb|drop|slip|gain|edge)", re.I)
MOVE = re.compile(r"\b(stocks|shares|markets|indexes|indices) (rise|fall|climb|drop|slip|gain|edge|rally|sink|tumble|jump)|\b(bolsas?|acciones|mercados) (suben|caen|ganan|pierden|repuntan)", re.I)
WEEKLY = re.compile(r"\bin the week\b|\bweek to\b|\bweekly\b|\bla semana\b|semanal|acumulado semanal", re.I)
EXPIRY_TEXT = {
    "quote": ("Market price of a single day; it no longer describes the current price.",
              "Precio de mercado de un solo día: ya no describe el precio actual."),
    "premarket": ("Pre-market note for a single day; that session is over.",
                  "Nota previa a la apertura de un solo día: esa jornada ya terminó."),
    "move": ("Market move of a single day; it no longer describes the current market.",
             "Movimiento del mercado de un solo día: ya no describe el mercado actual."),
    "weekly": ("Weekly summary; the week it describes is over.",
               "Resumen semanal: la semana que describe ya terminó."),
    "month": ("This rate was valid for one month only, and that month is over.",
              "Esta tasa regía solo para un mes, y ese mes ya terminó."),
    "watch": ("Everything this brief said to watch has already happened.",
              "Todo lo que esta nota decía vigilar ya ocurrió."),
}
KEEP_DAYS = 10

def expiry(b, today):
    """(kind, en, es) if brief b no longer describes the present on `today` (a date), else None."""
    try: ev = date.fromisoformat((b.get("eventDate") or "")[:10])
    except ValueError: return None
    text = " ".join(all_titles(b)) + " " + ((b.get("source") or {}).get("url") or "")
    kind = None
    if SNAPSHOT.search(text) and business_days_after(ev, today) >= 1: kind = "quote"
    elif PREMARKET.search(text) and business_days_after(ev, today) >= 1: kind = "premarket"
    elif MOVE.search(text) and not WEEKLY.search(text) and business_days_after(ev, today) >= 1: kind = "move"
    elif WEEKLY.search(text) and (today - ev).days >= 7: kind = "weekly"
    elif re.search(r"usury|usura", text, re.I):
        m = month_in(b.get("title")) or month_in((b.get("es") or {}).get("title"))
        if m:
            y = ev.year + (1 if m < ev.month - 6 else 0) - (1 if m > ev.month + 6 else 0)   # the named month closest to the event
            end = date(y + (m == 12), m % 12 + 1, 1)
            if today >= end: kind = "month"
    if not kind:
        dues = [w.get("due") for w in (b.get("watch") or []) if isinstance(w, dict)]
        if dues and all(isinstance(d, str) and re.match(r"^\d{4}-\d{2}-\d{2}$", d) for d in dues):
            if (today - date.fromisoformat(max(dues))).days > 3: kind = "watch"
    # Founder (9 Dec): prices (quotes, pre-market notes, one-day moves, weekly market summaries) go the next day as before;
    # every other story stays at least 10 days.
    if kind in ("watch", "month") and (today - ev).days < KEEP_DAYS: kind = None
    return (kind,) + EXPIRY_TEXT[kind] if kind else None

# ---------- withdrawn list (retracted.json) ----------
def load_retracted(raw):
    """retracted.json holds plain ids (older entries) and {id, date, reason, reason_es, url} entries the robot adds."""
    out = {}
    for x in raw if isinstance(raw, list) else []:
        if isinstance(x, str): out[x] = {"id": x}
        elif isinstance(x, dict) and isinstance(x.get("id"), str): out[x["id"]] = dict(x)
    return out
def dump_retracted(m):
    return [v if len(v) > 1 else k for k, v in sorted(m.items())]

# ---------- US Bureau of Labor Statistics, through its official Public Data API ----------
# www.bls.gov answers every automated request with "Access Denied" (403): its usage policy blocks bots on the website, and
# the RSS feed is on the website. The Public Data API (api.bls.gov) is the channel BLS offers for programs: v2 without a key
# allows 25 queries a day; this uses ONE query per run. Each release becomes a candidate whose source text is the official
# figures themselves, so the robot never fetches the blocked website.
BLS_API = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
BLS_GROUPS = [
    {"key": "empsit", "url": "https://www.bls.gov/news.release/empsit.nr0.htm", "name": "The Employment Situation",
     "series": [("CES0000000001", "Total nonfarm payroll employment, seasonally adjusted", "thousand jobs", "level"),
                ("LNS14000000", "Unemployment rate, seasonally adjusted", "%", "rate")]},
    {"key": "cpi", "url": "https://www.bls.gov/news.release/cpi.nr0.htm", "name": "Consumer Price Index",
     "series": [("CUSR0000SA0", "CPI for All Urban Consumers (CPI-U), all items, seasonally adjusted index", "index", "mom"),
                ("CUUR0000SA0", "CPI-U, all items, not seasonally adjusted index", "index", "yoy"),
                ("CUSR0000SA0L1E", "CPI-U, all items less food and energy, seasonally adjusted index", "index", "mom"),
                ("CUUR0000SA0L1E", "CPI-U, all items less food and energy, not seasonally adjusted index", "index", "yoy")]},
    {"key": "ppi", "url": "https://www.bls.gov/news.release/ppi.nr0.htm", "name": "Producer Price Index",
     "series": [("WPSFD4", "PPI for final demand, seasonally adjusted index", "index", "mom"),
                ("WPUFD4", "PPI for final demand, not seasonally adjusted index", "index", "yoy")]},
]
MONTH_NAMES = [m.capitalize() for m in "january february march april may june july august september october november december".split()]
def _fmt(v, nd=1): return ("{:,.%df}" % nd).format(v)
def bls_fetch(today, post=None, ua=None):
    """One POST to the BLS API for every series. Returns {series_id: [(year, month, value, footnotes), newest first]}."""
    ids = [s[0] for g in BLS_GROUPS for s in g["series"]]
    body = json.dumps({"seriesid": ids, "startyear": str(today.year - 1), "endyear": str(today.year)}).encode()
    if post is None:
        req = urllib.request.Request(BLS_API, data=body, headers=dict(ua or {}, **{"Content-Type": "application/json"}))
        with urllib.request.urlopen(req, timeout=40) as r: j = json.load(r)
    else: j = post(body)
    if j.get("status") != "REQUEST_SUCCEEDED": raise RuntimeError("BLS API: %s %s" % (j.get("status"), "; ".join(j.get("message") or [])[:200]))
    out = {}
    for s in (j.get("Results") or {}).get("series") or []:
        rows = []
        for d in s.get("data") or []:
            if not re.fullmatch(r"M(0[1-9]|1[0-2])", d.get("period", "")): continue
            try: rows.append((int(d["year"]), int(d["period"][1:]), float(d["value"]), [f.get("text") for f in d.get("footnotes") or [] if f and f.get("text")]))
            except (KeyError, ValueError): continue
        rows.sort(key=lambda r: (r[0], r[1]), reverse=True)
        out[s.get("seriesID")] = rows
    return out
def bls_items(today, data):
    """Candidates for releases of the month before `today` (released this month). Older periods are not news any more.
    Each candidate's `src` is the official figures; `link` carries #YYYY-MM so each monthly release has its own key."""
    out = []
    prev = (today.replace(day=1) - timedelta(days=1))
    for g in BLS_GROUPS:
        rows = {sid: data.get(sid) or [] for sid, _, _, _ in g["series"]}
        first = rows[g["series"][0][0]]
        if not first: continue
        y, m = first[0][0], first[0][1]
        if (y, m) != (prev.year, prev.month): continue
        lines, notes = [], set()
        for sid, label, unit, kind in g["series"]:
            r = rows[sid]
            cur = next((x for x in r if (x[0], x[1]) == (y, m)), None)
            if not cur: continue
            notes.update(cur[3])
            before = next((x for x in r if (x[0], x[1]) == ((y, m - 1) if m > 1 else (y - 1, 12))), None)
            ago = next((x for x in r if (x[0], x[1]) == (y - 1, m)), None)
            when, bwhen = "%s %d" % (MONTH_NAMES[m - 1], y), ("%s %d" % (MONTH_NAMES[before[1] - 1], before[0]) if before else "")
            if kind == "level" and before:
                lines.append("%s: %s thousand in %s, %s thousand in %s, a change of %s thousand." % (label, _fmt(cur[2], 0), when, _fmt(before[2], 0), bwhen, _fmt(cur[2] - before[2], 0)))
            elif kind == "rate" and before:
                lines.append("%s: %s%% in %s, %s%% in %s." % (label, _fmt(cur[2]), when, _fmt(before[2]), bwhen))
            elif kind == "mom" and before:
                lines.append("%s: %s in %s, %s in %s; change from the previous month: %s%%." % (label, _fmt(cur[2], 3), when, _fmt(before[2], 3), bwhen, _fmt(100 * (cur[2] / before[2] - 1))))
            elif kind == "yoy" and ago:
                lines.append("%s: %s in %s, %s a year earlier; change over 12 months: %s%%." % (label, _fmt(cur[2], 3), when, _fmt(ago[2], 3), _fmt(100 * (cur[2] / ago[2] - 1))))
        if not lines: continue
        title = "%s: %s %d (BLS data)" % (g["name"], MONTH_NAMES[m - 1], y)
        src = ("US Bureau of Labor Statistics, %s, data for %s %d, read from the BLS Public Data API on %s. Percent changes are computed "
               "by SignalPoint from the published index values and are rounded; BLS publishes its own rounded figures in the release. "
               % (g["name"], MONTH_NAMES[m - 1], y, today.isoformat())) + " ".join(lines) + ((" Notes from BLS: " + " ".join(sorted(notes))) if notes else "")
        out.append({"feed": "US Bureau of Labor Statistics", "grade": "A", "title": title, "link": "%s#%d-%02d" % (g["url"], y, m),
                    "desc": src[:600], "src": src, "date": today.isoformat()})
    return out
