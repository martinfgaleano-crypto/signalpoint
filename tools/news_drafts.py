"""SignalPoint news drafts. Collects recent items from public feeds and asks a model to write each as a SignalPoint brief
grounded ONLY in the fetched source text. Every draft goes through automated checks: the schema gate (tools/quality.cjs), a
check that every number in the summaries appears in the source, and a fact-check review by a second model (the "editor").
Drafts that pass all three are PUBLISHED AUTOMATICALLY to live/briefs-live.json (at most SP_MAX_PUBLISH per run), which the
site reads from the `drafts` branch. No person reviews a brief before it is published; the rest are held or rejected, and
every decision is written to <date>.json and audit-summary.json. A published brief is withdrawn by adding its id to retracted.json.
Each run also applies the deterministic checks of tools/news_checks.py: a draft that tells the same story as a live brief is held;
a live brief that shares its source with a withdrawn or an older brief is withdrawn (with its reason in retracted.json); a live
brief whose moment has passed (a one-day quote, a weekly summary...) expires: it leaves the home page and its page says why.
SP_LIFECYCLE=0 turns the automatic withdrawals and expiry off (duplicates are still held)."""
import collections, json, os, re, sys, time, html, subprocess, urllib.request, urllib.error, urllib.parse, xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
BOGOTA = timezone(timedelta(hours=-5))   # Colombia has no daylight saving; a story published at 7 p.m. in Bogotá is dated that day, not the next (UTC) one
OUT = sys.argv[1] if len(sys.argv) > 1 else "drafts"
KEY = os.environ.get("ANTHROPIC_API_KEY", "")
MODEL = os.environ.get("SP_MODEL", "claude-sonnet-5-5")
MAX_ITEMS = int(os.environ.get("SP_MAX_ITEMS", "8"))
REVIEW_MODEL = os.environ.get("SP_REVIEW_MODEL", "claude-opus-5-5")
# SP_MAX_PUBLISH: how many new briefs one run may publish (default 5). Set it to 0 to "draft and hold everything for manual
# approval": the run still drafts, checks and reviews, and still writes <date>.json, seen.json and audit-summary.json, but it adds
# nothing to live/briefs-live.json and writes no new Pro analysis (no backfill either). Held drafts are marked in the audit.
MAX_PUBLISH = max(0, int(os.environ.get("SP_MAX_PUBLISH", "5")))
# Daily target (Martin, 11 Dec 2026): at least 5 good stories a day, about 8 expected, never more than 12, all about the US or Colombia.
# DAY_MAX caps what all of the day's runs publish together; a day under DAY_MIN is flagged in audit-summary.json ("short_of_min").
DAY_MIN = int(os.environ.get("SP_DAY_MIN", "5")); DAY_MAX = int(os.environ.get("SP_DAY_MAX", "12"))
# Only relevant stories (Martin, 11 Dec 2026): the editor scores relevance 1-5; a story needs at least this to go live (was 3).
MIN_RELEVANCE = int(os.environ.get("SP_MIN_RELEVANCE", "4"))
# Every story goes live WITH its Pro analysis (Martin, 11 Dec 2026). Before a new draft starts, the run keeps this much
# money aside for the analysis of each story it will publish (a typical analysis: one or two writing + claim-check rounds).
INSIGHT_USD = float(os.environ.get("SP_INSIGHT_USD", "0.15"))
# Pro analyses on/off (Martin, 14 Dec 2026: paused while Pro is not on sale, so the whole money cap goes to news).
# "off": no analysis is written, no money is kept aside for one, and a story goes live without waiting for it.
PRO_ON = [os.environ.get("SP_INSIGHTS", "on").strip().lower() != "off"]
# A draft the editor holds for concrete issues gets ONE rewrite that fixes them, then a second editor review.
# Each fix costs one writing call and one editor call; at most SP_MAX_FIXES per run. Until 11 Dec about 2 of 3 drafts were held and dropped.
MAX_FIXES = max(0, int(os.environ.get("SP_MAX_FIXES", "4")))
# Only the US and Colombia (Martin, 11 Dec 2026). Another country's story is drafted only when it moves US or Colombian markets, and then its region is that market.
REGION_OK = re.compile(r"\b(US|Colombia)\b")
TOKENS = {"draft": {"in": 0, "out": 0}, "review": {"in": 0, "out": 0}}   # real usage reported by the API, to price each run
# Money cap (Martin, 11 Dec 2026): the AI credits are shared with LeadLens, 100 dollars in all; this robot may never spend more than
# SP_MONTH_USD a month. Spending is spread over the days left in the month (a Saturday or Sunday counts as half a day:
# fewer news, Martin asked on 11 Dec for weekend runs too), so the cap is never reached on day 10 and the
# rest of the month left empty. Before each call the worst case (its input plus the full max_tokens of output) must fit in
# today's allowance; after it, the real cost from the API's usage is added. Kept in spend.json on the drafts branch.
MONTH_USD = float(os.environ.get("SP_MONTH_USD", "45"))
PRICE = {"sonnet": (2.0, 10.0), "opus": (4.0, 20.0), "haiku": (0.5, 2.5), "": (10.0, 50.0)}   # dollars per million tokens (in, out); unknown models priced high
MAX_OUT = 4000
# How much the writer thinks before it writes (thinking tokens are billed as output). "default": the model's own setting
# (Sonnet 5.5: adaptive thinking, effort high); "off": no thinking ({"type": "between_tools"}, Sonnet 5.5 only); "low"/"medium": a lower effort.
# The editor (Opus 5.5) always keeps its own setting: it is the quality check.
DRAFT_THINKING = os.environ.get("SP_DRAFT_THINKING", "default")
IN_INSIGHT = [False]   # the Pro analysis keeps the model's full thinking: only the news drafts think less
def thinking_fields(model, kind):
    if kind != "draft" or IN_INSIGHT[0] or DRAFT_THINKING == "default" or "sonnet-5-5" not in model: return {}
    if DRAFT_THINKING == "off": return {"thinking": {"type": "between_tools"}}
    if DRAFT_THINKING in ("low", "medium"): return {"output_config": {"effort": DRAFT_THINKING}}
    return {}
def price(model):
    return next(v for k, v in PRICE.items() if k and k in model) if any(k and k in model for k in PRICE) else PRICE[""]
SPEND = {"month": 0.0, "today_before": 0.0, "run": 0.0, "allow_today": MONTH_USD, "limit": MONTH_USD, "month_key": "", "day_key": ""}
def day_weight(d):
    """A weekday counts 1, a Saturday or Sunday 0.5: fewer news on weekends, so half the money."""
    return 1.0 if d.weekday() < 5 else 0.5
def days_left(d):
    """Days from d to the end of its month, d included, weekends counted as half."""
    n, x = 0.0, d
    while x.month == d.month: n += day_weight(x); x += timedelta(days=1)
    return max(0.5, n)
def spend_load(today):
    p = os.path.join(OUT, "spend.json"); data = json.load(open(p)) if os.path.exists(p) else {}
    mk = today[:7]; days = data.get(mk, {})
    SPEND.update(month_key=mk, day_key=today, run=0.0, today_before=float(days.get(today, 0.0)),
                 month=sum(float(v) for k, v in days.items() if k != today))
    left = max(0.0, MONTH_USD - SPEND["month"])
    _d = datetime.fromisoformat(today).date()
    SPEND["allow_today"] = left * day_weight(_d) / days_left(_d)
    # a morning run keeps half of what is left today for the afternoon run
    SPEND["limit"] = SPEND["allow_today"] if datetime.now(BOGOTA).hour >= 12 else SPEND["today_before"] + max(0.0, SPEND["allow_today"] - SPEND["today_before"]) / 2
def spend_save():
    p = os.path.join(OUT, "spend.json"); data = json.load(open(p)) if os.path.exists(p) else {}
    mk, dk = SPEND["month_key"], SPEND["day_key"]
    if not mk: return
    data.setdefault(mk, {})[dk] = round(SPEND["today_before"] + SPEND["run"], 4)
    json.dump(data, open(p, "w"), indent=1)
def spend_summary():
    return {"run_usd": round(SPEND["run"], 4), "today_usd": round(SPEND["today_before"] + SPEND["run"], 4), "allow_today_usd": round(SPEND["allow_today"], 4),
            "run_limit_usd": round(SPEND["limit"], 4), "month_usd": round(SPEND["month"] + SPEND["today_before"] + SPEND["run"], 4), "month_cap_usd": MONTH_USD}
# Hard spend cap: model calls allowed in ONE run. "draft" = calls to SP_MODEL (writing briefs and Pro analysis),
# "review" = calls to SP_REVIEW_MODEL (editor review of briefs and claim check of analysis). Measured runs used 11 to 19 of each (Nov 24-26, 2026); 24 covers a full run (6 briefs + 9 analyses).
# When a limit is reached the run stops drafting, publishes only what was already fully checked, and records it in the audit.
LIMITS = {"draft": max(0, int(os.environ.get("SP_MAX_DRAFT_CALLS", "24"))), "review": max(0, int(os.environ.get("SP_MAX_REVIEW_CALLS", "24")))}
CALLS = {"draft": 0, "review": 0}
BUDGET_HIT = []
class BudgetExceeded(RuntimeError): pass
def budget_left(kind): return LIMITS[kind] - CALLS[kind]
def budget_note(where):
    msg = "%s: call or money budget reached (draft %d/%d, review %d/%d, US$%.2f of US$%.2f this run)" % (where, CALLS["draft"], LIMITS["draft"], CALLS["review"], LIMITS["review"], SPEND["today_before"] + SPEND["run"], SPEND["limit"])
    if not any(m.startswith(where + ":") for m in BUDGET_HIT): BUDGET_HIT.append(msg); print("BUDGET", msg)
KEEP_LIVE = 40
UA = {"User-Agent": "Mozilla/5.0 (SignalPoint news drafts; github.com/martinfgaleano-crypto/signalpoint)"}
FEEDS = [
    ("Federal Reserve", "https://www.federalreserve.gov/feeds/press_all.xml", "A"),
    ("US Energy Information Administration", "https://www.eia.gov/rss/todayinenergy.xml", "A"),
    ("Valora Analitik", "https://www.valoraanalitik.com/feed/", "B"),
    ("Portafolio", "https://www.portafolio.co/rss/economia.xml", "B"),
    ("La República", "https://www.larepublica.co/rss/", "B"),
    ("Bloomberg Línea", "https://www.bloomberglinea.com/arc/outboundfeeds/rss/category/mercados/?outputType=xml", "B"),
    ("Bloomberg Línea (economía)", "https://www.bloomberglinea.com/arc/outboundfeeds/rss/category/economia/?outputType=xml", "B"),
    ("Semana (economía)", "https://www.semana.com/arc/outboundfeeds/rss/category/economia/?outputType=xml", "B"),
    ("El Colombiano (negocios)", "https://www.elcolombiano.com/rss/negocios.xml", "B"),
    ("Federal Reserve (monetary policy)", "https://www.federalreserve.gov/feeds/press_monetary.xml", "A"),
    ("US Bureau of Economic Analysis", "https://apps.bea.gov/rss/rss.xml", "A"),
    ("US Securities and Exchange Commission", "https://www.sec.gov/news/pressreleases.rss", "A"),
    ("US Census Bureau (economic indicators)", "https://www.census.gov/economic-indicators/indicator.xml", "A"),
    ("CNBC Economy", "https://www.cnbc.com/id/20910258/device/rss/rss.html", "B"),
    ("CNBC Finance", "https://www.cnbc.com/id/10000664/device/rss/rss.html", "B"),
    ("NPR Business", "https://feeds.npr.org/1006/rss.xml", "B"),
    ("NPR Economy", "https://feeds.npr.org/1017/rss.xml", "B"),
    ("PBS NewsHour (economy)", "https://www.pbs.org/newshour/feeds/rss/economy", "B"),
    ("CBS MoneyWatch", "https://www.cbsnews.com/latest/rss/moneywatch", "B"),
    ("The Guardian (US business)", "https://www.theguardian.com/us/business/rss", "B"),
]
US_FEEDS = {"Federal Reserve", "US Bureau of Labor Statistics", "US Energy Information Administration", "Federal Reserve (monetary policy)", "US Bureau of Economic Analysis", "US Securities and Exchange Commission", "US Census Bureau (economic indicators)", "CNBC Economy", "CNBC Finance", "NPR Business", "NPR Economy", "PBS NewsHour (economy)", "CBS MoneyWatch", "The Guardian (US business)"}
US_MEDIA = {"CNBC Economy", "CNBC Finance", "NPR Business", "NPR Economy", "PBS NewsHour (economy)", "CBS MoneyWatch", "The Guardian (US business)"}
PRIORITY = re.compile(r"\bstocks?\b|\byields?\b|treasur|earnings|inflation|\bjobs\b|payrolls|unemployment|tariffs?|\bdollar\b|\bgdp\b|recession|interest rates?|rate (cut|hike)|nasdaq|s&p|dow\b|oil prices?|consumer spending|retail sales|housing starts|salario m[ií]nimo|econom[ií]a|bolsas?\b|premercado|mercados?\b|aranceles?|d[eé]ficit|deuda|fiscal|desempleo|exportaciones|importaciones|remesas|tasas?\b|recesi[oó]n|crecimiento|banrep|banco de la rep|\bdane\b|\bipc\b|inflaci|\btrm\b|d[oó]lar|peso colombiano|colcap|\bbvc\b|bolsa de valores|acci[oó]n(es)? de|ecopetrol|bancolombia|cibest|grupo argos|grupo sura|\bisa\b|\btes\b|tasa de (inter[eé]s|pol[ií]tica)|\bfed\b|fomc|\bcpi\b|\bppi\b|petr[oó]leo|brent|crude|treasury|bonos?|utilidad(es)?|resultados (trimestrales|financieros)|pib\b|calificaci[oó]n|fitch|moody|s&p", re.I)
# Bloomberg Línea covers all of Latin America: keep only what touches Colombia or the markets a Colombian reader follows.
# (Bloomberg's English site refuses programs, HTTP 403, and is behind a paywall, so the robot cannot read its articles.)
LATAM_FEEDS = {"Bloomberg Línea", "Bloomberg Línea (economía)"}
COLOMBIA_ANGLE = re.compile(r"colombi|colcap|banrep|banco de la rep|ecopetrol|bancolombia|peso colombiano|\bfed\b|reserva federal|wall street|petr[oó]leo|brent", re.I)
# Stories about another Latin American country only, with no Colombian angle, are not for this reader.
OTHER_LATAM = re.compile(r"urugua|argentin|chile|\bper[uú]\b|brasil|brazil|m[eé]xic|ecuador|venezuel|bolivia|paragua|panam[aá]", re.I)
# What touches a household's money comes first: prices, the dollar, rates, jobs, wages, fuel, rent, taxes.
POCKET = re.compile(r"inflaci|inflation|employment|federal reserve|fomc|\bcpi\b|\bipc\b|d[oó]lar|dollar|salario m[ií]nimo|minimum wage|wages?\b|tasas? de inter|interest rates?|rate (cut|hike)|\bfed\b|banrep|banco de la rep|empleo|desempleo|\bjobs?\b|jobless|unemployment|payrolls?|petr[oó]leo|\boil\b|gasolin|gas prices|arriendo|\brent\b|mortgage|hipotec|precios|prices|impuestos?|\btax(es)?\b|\bpib\b|\bgdp\b|cr[eé]dito|\bcdt\b|tariffs?|aranceles?|households?|hogares?|cost of living|costo de vida|groceries|ahorro|savings|pensi[oó]n|retirement|401\(k\)|health insurance|seguro m[eé]dico|\baca\b|medicaid|basic needs|paycheck|afford", re.I)
# a household word in the headline counts double: an oil company's listing that mentions "petróleo" once in its summary is not about your money
def pocket(c): return 2 * len(POCKET.findall(c["title"])) + len(POCKET.findall(c.get("desc", "")[:300]))
# A US outlet headline that starts with one name and a colon ("Peterson: Why ...") is a columnist's view, not news.
COLUMN = re.compile(r"^[A-Z][a-z]+:\s")
def off_topic(c):
    t = c["title"] + " " + c["desc"]
    if c["feed"] in US_MEDIA and COLUMN.search(c["title"]): return True
    return c["feed"] not in US_FEEDS and bool(OTHER_LATAM.search(c["title"])) and not re.search(r"colombi", t, re.I)
TOPICS = [("dollar", r"d[oó]lar|dollar|\btrm\b|peso colombiano"), ("rates", r"\bfed\b|federal reserve|fomc|banrep|banco de la rep|tasas?\b|interest rates?"), ("prices", r"inflaci|inflation|\bcpi\b|\bipc\b|precios|prices"),
          ("wage", r"salario m[ií]nimo|minimum wage|wages?\b"),
          ("housing", r"arriendo|vivienda|hipotec|\brent\b|mortgage|housing"), ("household", r"household|hogar|cost of living|costo de vida|gastos|basic needs|paycheck|afford"),
          ("savings", r"ahorro|savings|\bcdt\b|pensi[oó]n|retirement|401\(k\)"), ("health", r"health insurance|seguro m[eé]dico|\baca\b|medicaid|\beps\b"),
          ("jobs", r"employment|empleo|desempleo|\bjobs?\b|jobless|unemployment|payrolls?"), ("oil", r"petr[oó]leo|\boil\b|gasolin|crude|brent"),
          ("taxes", r"impuesto|reforma tributaria|\btax(es)?\b|fiscal")]
FED = re.compile(r"\bfed\b|federal reserve|fomc|reserva federal", re.I)
def topic_key(title, us):
    """A topic per market (prices in Colombia and prices in the US are two stories), except the Fed, which is one for both."""
    tp = topic({"title": title, "desc": ""})
    if tp is None: return None
    return "fed" if FED.search(title) else tp + (":us" if us else ":co")
def topic(c):
    for name, rx in TOPICS:
        if re.search(rx, c["title"], re.I): return name
    return None
def stems(t):
    import unicodedata
    t = unicodedata.normalize("NFKD", t.lower()).encode("ascii", "ignore").decode()
    return {w[:5] for w in re.findall(r"[a-z]{4,}", t)}
US_INDEX = re.compile(r"s&p 500|wall street|nasdaq|dow jones", re.I)
def first_run(mixed, n, topics_today=(), outlets_today=None):
    """One run: at most n drafts, each touching a household's money, each on its own topic (also against what
    was already published today), media one per outlet and at most half the run per market; the rest waits."""
    head, rest, used, topics, per_market = [], [], set(), set(), {True: 0, False: 0}
    # topics already published today, as (topic, headline): a second story on one is fine if it is new news, a third is not
    day = collections.Counter(t for t, _ in topics_today)
    said = {}
    for t, title in topics_today: said.setdefault(t, []).append(stems(title))
    for c in mixed:
        us = c["feed"] in US_FEEDS
        media = c.get("grade") != "A"
        tp = topic_key(c["title"], us)
        # a household word in the headline, and a named topic unless the headline is plainly about the household
        ok = pocket(c) >= 2 and (tp is not None or pocket(c) >= 3) and (tp is None or (tp not in topics and day[tp] < 2 and all(len(stems(c["title"]) & w) < 3 for w in said.get(tp, []))))
        if media and not us and US_INDEX.search(c["title"]) and not re.search("colombi", c["title"], re.I): ok = False   # Wall Street in the Colombian half
        if media: ok = ok and (outlets_today or {}).get(house(c["feed"]), 0) < 2   # at most two stories a day from one outlet
        if media: ok = ok and house(c["feed"]) not in used and per_market[us] < max(1, n // 2)
        if len(head) < n and ok:
            head.append(c); tp and topics.add(tp)
            if media: used.add(house(c["feed"])); per_market[us] += 1
        else: rest.append(c)
    return head, rest
def house(feed): return feed.split(" (")[0].replace(" Economy", "").replace(" Finance", "").replace(" Business", "")   # CNBC Economy and CNBC Finance are one outlet
def event_key(title):
    """Same release from two agencies (BEA and Census both publish the trade report): same key."""
    t = re.sub(r"\b(january|february|march|april|may|june|july|august|september|october|november|december|enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)\b|\b(19|20)\d\d\b", " ", title.lower())
    return re.sub(r"[^a-z0-9]+", "", t)[:60]
FIG = re.compile(r"\d+[.,/]\d+")
def same_figure(title, other):
    """Two stories quoting the same distinctive figure (6,62 %; 23/5) are the same event, whatever the outlet."""
    mine = {f.replace(",", ".") for f in FIG.findall(title)}
    theirs = {f.replace(",", ".") for t in (other.get("title", ""), (other.get("es") or {}).get("title", "")) for f in FIG.findall(t or "")}
    return bool(mine & theirs)
def fresh(c):
    """Published today, Bogotá time (the feed date). Until 11 Dec most of a day's runs went to the day before's stories."""
    return c.get("date") == datetime.now(BOGOTA).date().isoformat()
def by_source(q, shown=None):
    """Round-robin across outlets, keeping each outlet's own order, so one prolific feed cannot fill a run.
    Official releases (grade A) keep the lead; among media, the outlet least seen on the site goes first."""
    shown = shown or {}
    groups = {}
    for c in q: groups.setdefault(house(c["feed"]), []).append(c)
    lists = list(groups.values())
    vol = {}
    for c in q: vol[house(c["feed"])] = vol.get(house(c["feed"]), 0) + 1
    # ties: the outlet with fewer stories today first, since a big feed gets other chances
    # what touches a household's money first (official or not); among those, the outlet least seen on the site, then the smaller feed
    lists.sort(key=lambda g: (not fresh(g[0]), -min(pocket(g[0]), 4) if "desc" in g[0] else 0, g[0].get("grade") != "A", shown.get(house(g[0]["feed"]), 0), vol[house(g[0]["feed"])]))
    out = []
    while any(lists):
        for g in lists:
            if g: out.append(g.pop(0))
    return out
SKIP = re.compile(r"entrevista|festival|\bexpo\b|vacantes|navide|concierto|turismo|viajeros|quarterly financial report|kalshi|sports?\b|deport|f[uú]tbol|opini[oó]n|columna|commentary|op-ed|prefiere|potencial de alza|top picks|stocks? to buy|acciones favoritas|recomienda|^watch(\s+live)?:|gen z\b|millennials|dating\b|cheaper dates|premercado|bolsas (europeas|asi[aá]ticas)|european (stocks|shares)|asian (stocks|shares)", re.I)   # the last ones read as buy advice
def get(url, timeout=40):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r: return r.read()
def text_of(raw):
    s = raw.decode("utf-8", "replace")
    s = re.sub(r"(?is)<(script|style|nav|header|footer|aside)[^>]*>.*?</\1>", " ", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s); s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()
import news_checks as NC
LIFECYCLE = os.environ.get("SP_LIFECYCLE", "1") != "0"
OPINION_URL = re.compile(r"/(analisis|opinion|columnistas?|columnas?|blogs?)/", re.I)
OPINION_TXT = re.compile(r"columna de opini|opinion column|\bcolumnist|op-ed", re.I)
def opinion_piece(c):
    """An opinion column, by its address or its description (the robot publishes facts, not opinion)."""
    return bool(OPINION_URL.search(c.get("link", "")) or OPINION_TXT.search(c.get("title", "") + " " + c.get("desc", "")))
def items():
    out, log = [], {}
    try:   # BLS through its official API (its website, and so its RSS feed, refuses programs: HTTP 403)
        b = NC.bls_items(datetime.now(timezone.utc).date(), NC.bls_fetch(datetime.now(timezone.utc).date(), ua=UA))
        out += b; log["US Bureau of Labor Statistics"] = "%d via api.bls.gov (%s)" % (len(b), ", ".join(x["title"] for x in b) or "no release from last month yet")
    except Exception as e:
        log["US Bureau of Labor Statistics"] = "error (api.bls.gov): " + repr(e)[:120]
    cutoff = datetime.now(timezone.utc) - timedelta(hours=72)
    for name, url, grade in FEEDS:
        try:
            root = ET.fromstring(get(url)); n = 0; sample = ""
            for it in root.iter("item"):
                if not sample: sample = (it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date") or "none")[:40]
                title = (it.findtext("title") or "").strip(); link = (it.findtext("link") or "").strip()
                desc = text_of((it.findtext("description") or "").encode()); pub = it.findtext("pubDate") or ""
                try:
                    from email.utils import parsedate_to_datetime
                    when = parsedate_to_datetime(pub).astimezone(timezone.utc)
                except Exception:
                    try:
                        w = datetime.fromisoformat(pub.strip().replace(" ", "T"))
                        # A date with no zone is UTC: Valora Analitik's feed listed its Dec 7 inflation story at 23:30,
                        # and the article itself says 18:28 -05:00. Read as Bogotá time it became Dec 8.
                        when = (w if w.tzinfo else w.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
                    except Exception: when = None
                if not title or not link.startswith("https://") or not when or when < cutoff: continue
                out.append({"feed": name, "grade": grade, "title": title, "link": link, "desc": desc[:600], "date": (when or datetime.now(timezone.utc)).astimezone(BOGOTA).date().isoformat()}); n += 1
            log[name] = f"{n} (first date: {sample})"
        except Exception as e:
            log[name] = "error: " + repr(e)[:120]
    return out, log
SCHEMA = """Number format: in English fields use English notation (US$2,540 million, 144.7); in Spanish fields use Colombian notation (US$2.540 millones, 144,7). Never copy Spanish number notation into English text.
Return ONE JSON object, no prose, with exactly these keys:
{"title": English headline of at most 95 characters (count them; Spanish title also at most 105), factual, no hype, attribute claims to who made them (say "some workers", not "workers", when the source says only part of a group);
   no click hooks copied from the outlet ("se destapa", "Confirmado:", "revela", "here's why", questions); every figure with its unit and what it is (say "the dollar fell 33 pesos to 3,490 pesos", not "$33.12 lower at $3,490");
   written for a reader with no finance training: say what happened in everyday words (subject + plain verb + figure), e.g. "Investors expect the Fed to raise rates this week" not "Markets price Fed hike";
   no market jargon in either title (no "price in"/"descuentan", "tightening"/"ajuste", "hawkish", "dovish", "consensus"/"consenso", "nonfarm payrolls"/"nómina no agrícola", "H2"/"2S", "IPO"/"OPI", "EBITDA", "basis points"/"puntos básicos", "yield"/"rendimiento");
   spell out what an acronym stands for or use a common word instead, except Fed, DANE, BanRep, PIB/GDP, IPC/CPI, S&P 500 and Colcap,
 "category": one of "Central banks","Macro data","Earnings","M&A","Corporate","Regulation","Commodities","Geopolitics","Other" (the dollar, interest rates, inflation, jobs and stock-market moves are "Macro data", or "Central banks" when a central bank decided or said it; "Other" only when nothing else fits),
 "region": "Colombia" or "US" ("US / Global" when a US event moves markets worldwide). SignalPoint covers only the US and Colombia: a story about another country is acceptable only when the source shows how it moves prices, rates, the dollar, oil or stocks in the US or Colombia, and then region is the market it moves,
 "eventDate": "YYYY-MM-DD" (the day the event happened, not in the future),
 "evidence": "A" if the source is the primary document (central bank, statistics office, company filing, the survey's own publisher), "B" if attributed press reporting, "C" if a single unconfirmed report; when the press article names an official document (a survey, a report, a decision), say who published it in the summary (e.g. "according to the ANIF survey"),
 "source": {"name": who published it, "url": the exact source URL given},
 "summary": 2-4 English sentences with only figures that appear in the source text, in plain words; if a technical term is unavoidable, explain it in the same sentence,
 "actors": 2-4 items {"name": who is affected, "ticker": "" or a real ticker, "impact": "favorable"|"adverse"|"mixed"|"undetermined", "reason": one sentence on the channel},
 "watch": 2-3 items {"text": an observable follow-up, "due": "YYYY-MM-DD" or "", "status": "open", "kind": "observation", "note": how it will be checked}; a follow-up never limits what can happen ("Will the bank hold or raise?" leaves out a cut: write "What will the bank decide on its next meeting?"), and when the source gives the date of the next decision, put it in "due"; a legal deadline is a deadline, not the date it will happen ("by December 30 at the latest"),
 "unknowns": 2-3 short open questions the source leaves unanswered,
 "tags": up to 6 short tags,
 "meaning": {"moves": 0-4 items {"en": an everyday thing a reader in the story's country pays, earns, saves or owes (e.g. "Loan and card rates", "What a CDT pays" (in a US story say "CD", never "CDT"), "The dollar in pesos", "Prices at the store", "Jobs and raises"), "es": the same in Spanish,
   "dir": 1 if standard textbook economics says it tends to go up after this event, -1 down, 0 stays, "good": 1 if that movement is good for an ordinary household, -1 bad, 0 depends on the person (with dir 0, judge what staying put means: loan rates that stay high are -1, what a CDT pays staying high is 1),
   "why_en"/"why_es": one plain sentence on the usual mechanism, written as a tendency ("tends to", "suele"), never a forecast or a date. When prices keep rising but more slowly, do not write "Prices at the store" with dir -1 (it reads as prices falling): write "How fast prices rise" / "Qué tan rápido suben los precios" with dir -1. "The dollar in pesos" always has good 0: a higher dollar hurts whoever pays in dollars and helps whoever receives them (remittances, exporters, freelancers paid abroad); when the story reports the dollar's own move, its row follows that move (it fell: dir -1), never a later "if it happens"}};
   use an empty list when the story does not move anything a household feels; only widely accepted mechanisms (central-bank rates and loans, inflation and purchasing power, the exchange rate and imports, oil and the peso, jobs and spending); for an opinion, a forecast or a proposal, describe what tends to happen IF it happens and start why with "If it happens," / "Si pasa,",
 "es": {"title": Spanish title, "summary": Spanish summary, "actors": [{"name","reason"} same order], "watch": [{"text","note"} same order], "unknowns": [same order]}}
Voice (both languages): write like a person explaining the news to a friend who is smart but not in finance. Short sentences, plain verbs (is, rose, fell, has; es, subió, bajó, tiene).
Titles say the fact first, in the order a person would say it: "La inflación en Colombia subió a 6,62 % en noviembre", not "DANE: inflación anual fue 6,62 % en noviembre, frente a 6,30 %". Use "Who: ..." only when who said it is the news. Name the source in the title only for an opinion or a disputed claim; official data does not need "según el DANE" (the source is shown under the title).
Never write: em or en dashes (use a comma, a period or "a" between numbers: "60 % a 64 %"); "not X but Y" / "no es X, es Y"; lists of three for rhythm; a closing sentence that repeats the point; "X, citing Y, reports that" / "X, citando a Y, informa que" (just say what Y found); sentences about the text itself ("as the text indicates", "como indica el texto");
words that sound machine-made: key, crucial, pivotal, landscape, robust, underscore, highlight, notably, amid, poised; clave, crucial, panorama, robusto, subraya, destaca, en medio de, se perfila, cabe destacar, asequibilidad, presiones a la baja. Spanish must read as written in Colombia, not translated from English.
Rules: use ONLY the source text provided; never invent numbers, quotes or dates; if the text does not support a field, be conservative ("undetermined"). At least one actor must be "favorable", "adverse" or "mixed" with the reason the source gives; a story where every actor is "undetermined" is not published.
Never recommend buying, selling or holding anything, never give price targets or confidence scores. Spanish must be neutral Colombian Spanish (no voseo)."""
def _call(messages, model=None, kind="draft"):
    if budget_left(kind) <= 0: raise BudgetExceeded(kind + " call budget reached")   # checked before any request is sent
    m = model or MODEL; pin, pout = price(m)
    body = json.dumps(dict({"model": m, "max_tokens": MAX_OUT, "messages": messages}, **thinking_fields(m, kind))).encode()
    worst = (len(body) / 3.0 * pin + MAX_OUT * pout) / 1e6   # about 3 characters a token or more: a generous input count
    if SPEND["today_before"] + SPEND["run"] + worst > SPEND["limit"]:
        raise BudgetExceeded("money: this run's share of the monthly cap (US$%.2f today of US$%.0f a month) is used" % (SPEND["allow_today"], MONTH_USD))
    CALLS[kind] += 1
    return _http(body, kind, m)
def _http(body, kind="draft", model=""):
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={"x-api-key": KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r: j = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError("API %s: %s" % (e.code, e.read()[:300].decode("utf-8", "replace")))
    u = j.get("usage") or {}
    ti, to = int(u.get("input_tokens") or 0) + int(u.get("cache_creation_input_tokens") or 0) + int(u.get("cache_read_input_tokens") or 0), int(u.get("output_tokens") or 0)
    TOKENS[kind]["in"] += ti; TOKENS[kind]["out"] += to
    pin, pout = price(model or MODEL); SPEND["run"] += (ti * pin + to * pout) / 1e6
    return "".join(c.get("text", "") for c in j.get("content", []))
def _parse(t):
    i = t.find("{")
    if i < 0: raise ValueError("no JSON object")
    obj, _ = json.JSONDecoder().raw_decode(t[i:])
    return obj
def claude(prompt):
    msgs = [{"role": "user", "content": prompt + "\n\nOutput only the JSON object. Use straight double quotes for JSON strings; inside text use « » or single quotes, never unescaped double quotes."}]
    t = _call(msgs)
    try: return _parse(t)
    except Exception as e:
        msgs += [{"role": "assistant", "content": t}, {"role": "user", "content": "That was not valid JSON (" + str(e)[:120] + "). Return the same brief again as one valid JSON object and nothing else."}]
        return _parse(_call(msgs))
NUM = re.compile(r"(?<![\w.,])(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)")
def _norm(n):
    n = n.strip(".,")
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", n): return [n.replace(".", "").replace(",", "")]   # thousands only
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+[.,]\d+", n): body, dec = n[:-len(re.split(r"[.,]", n)[-1]) - 1], re.split(r"[.,]", n)[-1]; return [body.replace(".", "").replace(",", "") + "." + dec]
    return [n.replace(",", ".")]
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?|enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre"
def pub_day(text, m, pub_date):
    """The publication day written as a date ("Dec. 11", "11 de diciembre"): it comes from the feed, not the article text.
    11 Dec 2026: the Dec 11 dollar story was held because "11" was not in the page text."""
    try: day = int(str(pub_date)[8:10])
    except ValueError: return False
    if not re.fullmatch(r"\d{1,2}", m.group(1)) or int(m.group(1)) != day: return False
    return bool(re.match(r"\s*(?:de\s+)?(?:" + MONTH + r")\b", text[m.end():], re.I) or re.search(r"\b(?:" + MONTH + r")\s*$", text[:m.start()], re.I))
def numbers_supported(b, src, pub_date=""):
    """Every number in the summaries (except years, small integers and the publication day) must appear in the source text."""
    pool = set()
    for m in NUM.finditer(src):
        for v in _norm(m.group(1)): pool.add(v); pool.add(v.rstrip("0").rstrip(".") if "." in v else v)
    missing = []
    for text in (b.get("summary", ""), (b.get("es") or {}).get("summary", "")):
        for m in NUM.finditer(text):
            if pub_date and pub_day(text, m, pub_date): continue
            for v in _norm(m.group(1)):
                if re.fullmatch(r"(19|20)\d\d", v) or (re.fullmatch(r"\d", v)): continue
                vv = v.rstrip("0").rstrip(".") if "." in v else v
                if v not in pool and vv not in pool: missing.append(m.group(1))
    return sorted(set(missing))
# Words a reader without finance training does not know. Not a gate: listed in the audit so the editor of record can see them.
JARGON = re.compile(r"\b(se destapa|confirmado|here'?s why|price[sd]? in|pricing in|descuenta[n]?|tightening|hawkish|dovish|consensus|consenso|nonfarm|n[óo]mina no agr[íi]cola|H[12]|[12]S|IPO|OPI|EBITDA|basis points?|puntos b[áa]sicos|yields?)\b", re.I)
def jargon(b): return sorted({m.group(0) for t in (b.get("title", ""), (b.get("es") or {}).get("title", "")) for m in JARGON.finditer(t or "")})
REVIEW = """You are SignalPoint's fact-checking editor. Compare the DRAFT brief with the SOURCE TEXT.
Return ONE JSON object: {"pass": true|false, "relevance": 1-5, "issues": ["..."]}.
Fail ("pass": false) if ANY of these is true: a fact, number, date, name or attribution in the draft is not supported by the source;
the eventDate is not the date of the event or publication in the source; the evidence grade is too high for the source (press = B);
the text recommends buying, selling or holding, or gives a price target; the Spanish and English versions disagree;
an actor's impact is asserted without support in the source;
the story is mainly about a country other than the US or Colombia and the source does not show a concrete effect on prices, rates, the dollar, oil or stocks in the US or Colombia;
the title or summary would confuse a reader with no finance training (unexplained jargon, a figure without its unit or date); a "meaning" move contradicts standard textbook economics, is written as a forecast instead of a tendency, or its "good" sign is wrong for an ordinary household (the dollar in pesos is always "good": 0); a "watch" item leaves out a possible outcome (e.g. only "hold or raise"). relevance: how useful this is for a young Colombian following markets
(5 = central bank, inflation, GDP, the peso, major listed companies; 1 = lifestyle or minor local news). List concrete issues; empty if none.
Cosmetic points that leave the brief neither wrong nor confusing (category choice, a small wording difference, style) go in "minor": {"minor": ["..."]}. They never fail the draft."""
def settle(rv):
    """An editor verdict held only for points it calls minor is a pass (11 Dec: the Dec 11 dollar story was held only for its category)."""
    if isinstance(rv, dict) and rv.get("pass") is False and rv.get("issues") and all(str(i).strip().lower().startswith("minor") for i in rv["issues"]):
        rv["minor"] = list(rv.get("minor") or []) + rv["issues"]; rv["issues"] = []; rv["pass"] = True; rv["settled"] = "only minor points"
    return rv
def review(b, src, feed_date=""):
    t = _call([{"role": "user", "content": REVIEW + "\n\nDRAFT:\n" + json.dumps(b, ensure_ascii=False) + "\n\nPUBLICATION DATE (from the publisher's feed): " + (feed_date or "unknown") + "\n\nSOURCE TEXT:\n" + src[:9000] + "\n\nOutput only the JSON object."}], model=REVIEW_MODEL, kind="review")
    return settle(_parse(t))
FIX = """The editor held your DRAFT brief for the ISSUES listed below. Rewrite the brief so every issue is fixed, using only the SOURCE TEXT.
Change only what the issues require. When the source cannot support a claim, remove it or mark the actor "undetermined"; never reword an unsupported claim to keep it.
Keep the same JSON keys and every rule above."""
def fix(b, src, c, issues):
    prompt = (f"{SCHEMA}\n\n{FIX}\n\nISSUES:\n" + "\n".join("- " + str(i)[:500] for i in issues[:8]) + "\n\nDRAFT:\n" + json.dumps(b, ensure_ascii=False)
              + f"\n\nSource: {c['feed']} (evidence grade suggested: {c['grade']})\nURL: {c['link']}\nPublished: {c['date']}\n\nSOURCE TEXT:\n{src}")
    return claude(prompt)
# Dec 17, 2026: on Dec 15 the title said the dollar fell ("bajó $4,57") while the robot's own row said "The dollar in pesos" up
# ("If it happens, ..." about a later event). A row about the dollar itself that points against the move the title reports is
# dropped before the checks; the rest of the story stays. A thousands dot ("$3.502,50") does not end the clause, a decimal one does.
_USD_DOWN = r"baj[oó]|baja|bajan|cay[oó]|cae|caen|retrocedi[oó]|retrocede|cedi[oó]|fell|falls|dropped|drops|declined|declines|lower|down"
_USD_UP = r"subi[oó]|sube|suben|aument[oó]|gan[oó]|repunt[oó]|rose|rises|climbed|climbs|gained|gains|jumped|higher|up"
_USD_RX = re.compile(r"\b(?:d[oó]lar|dollar|trm)\b(?:[^;:.?!]|\.(?=\d{3}(?!\d))){0,60}?\b(" + _USD_DOWN + "|" + _USD_UP + r")(?![a-z0-9áéíóúñü])", re.I)
def headline_usd_dir(b):
    """1 or -1 when the title (English or Spanish) says the dollar itself rose or fell; 0 when it does not say, or both ways."""
    dirs = set()
    for t in (b.get("title"), (b.get("es") or {}).get("title")):
        m = _USD_RX.search(str(t or "").lower())
        if m: dirs.add(-1 if re.fullmatch(_USD_DOWN, m.group(1), re.I) else 1)
    return dirs.pop() if len(dirs) == 1 else 0
def drop_contradicting_usd(b):
    """Removes meaning rows about the dollar's own price that point against the move the title reports. Returns what it removed."""
    d, m = headline_usd_dir(b), b.get("meaning")
    if not d or not isinstance(m, dict) or not isinstance(m.get("moves"), list): return []
    bad = [x for x in m["moves"] if isinstance(x, dict) and re.search(r"d[oó]lar|dollar", f"{x.get('en','')} {x.get('es','')}", re.I)
           and not re.search(r"cr[eé]dit|loan|deuda|debt", f"{x.get('en','')} {x.get('es','')}", re.I) and x.get("dir") == -d]
    if bad: m["moves"] = [x for x in m["moves"] if x not in bad]
    return [x.get("en") for x in bad]
def region_check(b, v):
    if v.get("ok") and not REGION_OK.search(str(b.get("region") or "")):
        return {"ok": False, "errors": ["region is not the US or Colombia: " + str(b.get("region"))[:60]]}
    return v
def validate(b, today):
    js = "const q=require('./tools/quality.cjs');const b=JSON.parse(require('fs').readFileSync(0,'utf8'));console.log(JSON.stringify(q.validateBrief(b,{today:process.argv[1],maxAgeDays:4,requireMeaning:true,requireClearImpact:true})))"
    r = subprocess.run(["node", "-e", js, today], input=json.dumps(b), capture_output=True, text=True)
    try: return json.loads(r.stdout)
    except Exception: return {"ok": False, "errors": ["validator failed: " + r.stderr[:200]]}
def slug(s): return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:48]
def money_for_draft(extra=0.0):
    """A new draft is started only if a writing call and an editor call both still fit (worst case), so nothing is written that cannot be reviewed.
    extra: money kept aside, e.g. for the Pro analysis of the stories this run will publish."""
    w = extra + (20000 / 3.0 * price(MODEL)[0] + MAX_OUT * price(MODEL)[1]) / 1e6 + (30000 / 3.0 * price(REVIEW_MODEL)[0] + MAX_OUT * price(REVIEW_MODEL)[1]) / 1e6
    return SPEND["today_before"] + SPEND["run"] + w <= SPEND["limit"]
FIXES = [0]
def main():
    os.makedirs(OUT, exist_ok=True); FIXES[0] = 0
    spend_load(datetime.now(BOGOTA).date().isoformat())
    today = datetime.now(timezone.utc).date().isoformat()
    seen_p = os.path.join(OUT, "seen.json"); seen = set(json.load(open(seen_p))) if os.path.exists(seen_p) else set()
    cand, feedlog = items()
    raw_cand = list(cand)
    def score(c): return len(PRIORITY.findall(c["title"] + " " + c["desc"]))
    cand = [c for c in cand if c["link"] not in seen and not SKIP.search(c["title"]) and (c["grade"] == "A" or score(c) >= 1)]
    cand = [c for c in cand if not opinion_piece(c)]   # Panel 14 dic: a column under /analisis/ passed as news of the day
    cand.sort(key=lambda c: (not fresh(c), -min(pocket(c), 4), c["grade"], -score(c)))   # today's news first (Martin, 11 Dec: "no veo las noticias de hoy")   # what touches a household.s money first, then official before media
    cand = [c for c in cand if not ((c["feed"].startswith("US Securities") or c["feed"].startswith("US Energy")) and score(c) < 1)]   # EIA: national fuel and oil prices, not one state's market
    cand = [c for c in cand if c["feed"] not in LATAM_FEEDS or COLOMBIA_ANGLE.search(c["title"] + " " + c["desc"])]
    cand = [c for c in cand if not off_topic(c)]
    _seen_t = set(); _dedup = []
    for c in cand:   # the same release often comes through two feeds (e.g. both Fed feeds)
        k = event_key(c["title"])
        if k in _seen_t: continue
        _seen_t.add(k); _dedup.append(c)
    cand = _dedup
    # the same story already live (same source, near-identical title, or same indicator and period): no draft, no model call
    lp0 = os.path.join(OUT, "live", "briefs-live.json")
    _d0 = datetime.fromisoformat(today).date()   # briefs that expire today are not "already live" for a new story
    live0 = [b for b in ((json.load(open(lp0)).get("briefs") or []) if os.path.exists(lp0) else []) if not NC.expiry(b, _d0)]
    past0 = past_briefs(today)
    dup_drop, _kept = [], []
    for c in cand:
        d = NC.duplicate_of(c, live0 + _kept) or NC.same_release(c, past0)
        if d: dup_drop.append({"title": c["title"], "url": c["link"], "duplicate_of": d[0], "why": d[1]}); seen.add(c["link"]); continue
        twin = next((o for o in live0 + _kept if same_figure(c["title"], o)), None)
        if twin: dup_drop.append({"title": c["title"], "url": c["link"], "duplicate_of": twin.get("id") or twin.get("title", ""), "why": "same distinctive figure"}); continue
        _kept.append(c)
    cand = _kept
    shown = {}
    for b in live0: k = house((b.get("source") or {}).get("name", "")); shown[k] = shown.get(k, 0) + 1
    us_q = by_source([c for c in cand if c["feed"] in US_FEEDS], shown); co_q = by_source([c for c in cand if c["feed"] not in US_FEEDS], shown); mixed = []
    while us_q or co_q:   # alternate the two markets so each run covers the US and Colombia
        if us_q: mixed.append(us_q.pop(0))
        if co_q: mixed.append(co_q.pop(0))
    today_topics = [(topic_key(b.get("title", ""), b.get("region") != "Colombia"), b.get("es", {}).get("title") or b.get("title", "")) for b in live0 if b.get("eventDate") == today]
    today_topics = [x for x in today_topics if x[0]]
    outlets_today = collections.Counter(house((b.get("source") or {}).get("name", "")) for b in live0 if b.get("eventDate") == today)
    run_now, later = first_run(mixed, MAX_ITEMS, today_topics, outlets_today)
    cand = run_now + later
    report = {"generatedAt": datetime.now(timezone.utc).isoformat(), "model": MODEL, "feeds": feedlog, "briefs": [], "rejected": []}
    report["candidates"] = {"from_feeds": len(raw_cand), "after_filter": len(cand), "sample": [c["title"][:90] for c in cand[:8]], "dropped": {"seen": sum(1 for c in raw_cand if c["link"] in seen), "skip": sum(1 for c in raw_cand if SKIP.search(c["title"])), "no_topic": sum(1 for c in raw_cand if c["grade"] != "A" and score(c) < 1), "duplicate": len(dup_drop)}, "raw_sample": [[c["grade"], score(c), c["title"][:70]] for c in raw_cand[:6]]}
    report["this_run"] = [c["feed"] + " | " + c["title"][:90] for c in run_now]   # what this run drafts; the rest waits
    report["duplicates_skipped"] = dup_drop   # candidates not drafted because the story is already live
    if not KEY:
        report["note"] = "ANTHROPIC_API_KEY is not set: candidates listed, no drafts written."
        report["candidates"] = cand[:20]
    for c in (run_now if KEY else []):
        # a new draft needs one writing call and one editor call; without both, stop here (the item stays unseen and comes back next run)
        will_publish = sum(1 for a in report.get("audit", []) if a.get("decision") == "publish")
        keep_aside = INSIGHT_USD * (will_publish + 1) if SB_KEY and PRO_ON[0] else 0.0   # the analysis of each story to publish, this one included
        if budget_left("draft") < 1 or budget_left("review") < 1 or not money_for_draft(keep_aside): budget_note("drafting stopped"); break
        if c.get("src"): src = c["src"][:9000]   # BLS: the official figures themselves (the website blocks programs)
        else:
            try: src = text_of(get(c["link"]))[:9000]
            except Exception as e: src = c["desc"]
        prompt = f"{SCHEMA}\n\nSource: {c['feed']} (evidence grade suggested: {c['grade']})\nURL: {c['link']}\nPublished: {c['date']}\nHeadline: {c['title']}\n\nSOURCE TEXT:\n{src}"
        try:
            b = claude(prompt)
        except BudgetExceeded: budget_note("drafting stopped"); break
        except Exception as e:
            report["rejected"].append({"title": c["title"], "url": c["link"], "errors": ["model call failed: " + repr(e)[:160]]}); continue
        if not isinstance(b, dict):
            report["rejected"].append({"title": c["title"], "url": c["link"], "errors": ["no JSON"]}); continue
        b.pop("id", None)
        if isinstance(b.get("source"), dict): b["source"]["url"] = c["link"]
        dropped = drop_contradicting_usd(b)
        v = region_check(b, validate(b, today))
        seen.add(c["link"])
        if v["ok"]:
            miss = numbers_supported(b, src, c["date"])
            try: rv = review(b, src, c["date"])
            except Exception as e: rv = {"pass": False, "relevance": 0, "issues": ["review failed: " + repr(e)[:120]]}
            ok = (not miss) and rv.get("pass") is True and int(rv.get("relevance") or 0) >= MIN_RELEVANCE
            first = None
            # held for concrete, fixable issues (not for low relevance): one rewrite and a second review
            issues = list(rv.get("issues") or []) + (["These figures are not in the source text: " + ", ".join(map(str, miss))] if miss else [])
            if not ok and issues and int(rv.get("relevance") or 0) >= MIN_RELEVANCE and FIXES[0] < MAX_FIXES and budget_left("draft") >= 1 and budget_left("review") >= 1:
                FIXES[0] += 1
                try:
                    b2 = fix(b, src, c, issues)
                    if isinstance(b2, dict):
                        b2.pop("id", None)
                        if isinstance(b2.get("source"), dict): b2["source"]["url"] = c["link"]
                        dropped = dropped + drop_contradicting_usd(b2)
                        v2 = region_check(b2, validate(b2, today))
                        if v2["ok"]:
                            miss2 = numbers_supported(b2, src, c["date"])
                            rv2 = review(b2, src, c["date"])
                            first = {"review": rv, "numbers_missing": miss}
                            b, miss, rv = b2, miss2, rv2
                            ok = (not miss) and rv.get("pass") is True and int(rv.get("relevance") or 0) >= MIN_RELEVANCE
                except BudgetExceeded: budget_note("fix stopped")
                except Exception as e: first = {"fix_failed": repr(e)[:160]}
            bid = f"{b['eventDate']}-{slug(b['title'])}"
            report["briefs"].append(dict({"id": bid}, **b))
            entry = {"id": bid, "title": b["title"], "url": c["link"], "gate": "pass", "numbers_missing": miss, "jargon": jargon(b),
                "review": rv, "decision": "publish" if ok else "hold", "reviewModel": REVIEW_MODEL}
            if first: entry["fixed"] = first   # the first review and what was fixed, for the record
            if dropped: entry["meaning_dropped"] = dropped   # rows about the dollar that went against the title
            report.setdefault("audit", []).append(entry)
        else:
            report["rejected"].append({"title": c["title"], "url": c["link"], "errors": v["errors"][:6]})
            report.setdefault("audit", []).append({"title": c["title"], "url": c["link"], "gate": "fail", "errors": v["errors"][:6], "decision": "reject"})
        time.sleep(2)
    day = os.path.join(OUT, f"{today}.json")
    if os.path.exists(day):   # several runs in one day add to the same file instead of replacing it
        try:
            old = json.load(open(day)); ids = {b["id"] for b in report["briefs"]}
            report["briefs"] = [b for b in old.get("briefs", []) if b["id"] not in ids] + report["briefs"]
            report["rejected"] = old.get("rejected", []) + report["rejected"]
            report["audit"] = old.get("audit", []) + report.get("audit", [])
        except Exception: pass
    json.dump(report, open(day, "w"), ensure_ascii=False, indent=1)
    json.dump(sorted(seen), open(seen_p, "w"))
    # drafts from earlier runs that were never reviewed (e.g. written before self-review existed) get reviewed now
    audited = {a.get("id") for a in report.get("audit", [])}
    for b in report["briefs"]:
        if b["id"] in audited or not KEY: continue
        if budget_left("review") < 1: budget_note("review of older drafts stopped"); break   # unreviewed drafts are never published
        try: src = text_of(get(b["source"]["url"]))[:9000]
        except Exception: continue
        miss = numbers_supported(b, src)
        try: rv = review({k: v for k, v in b.items() if k != "id"}, src)
        except Exception as e: rv = {"pass": False, "relevance": 0, "issues": ["review failed: " + repr(e)[:120]]}
        ok = (not miss) and rv.get("pass") is True and int(rv.get("relevance") or 0) >= MIN_RELEVANCE
        report.setdefault("audit", []).append({"id": b["id"], "title": b["title"], "url": b["source"]["url"], "gate": "pass", "numbers_missing": miss, "review": rv, "decision": "publish" if ok else "hold", "reviewModel": REVIEW_MODEL})
    publish(report, today)
INSIGHT = """You write the SignalPoint Pro analysis of one market news brief. Use only the BRIEF and the SOURCE TEXT plus widely accepted economics.
Return ONE JSON object: {"en": [[heading, paragraph], x4], "es": [[heading, paragraph], x4]} with exactly these headings in this order:
en: "What it means", "Scenarios", "Who feels it first", "What would change things"
es: "Qué significa", "Escenarios", "Quién lo siente primero", "Qué cambiaría las cosas"
Rules: each paragraph 35-70 words, plain words; scenarios are conditional (if X, then Y tends to...), never predictions; never recommend buying, selling or holding anything and give no price targets;
use only numbers that appear in the source text; English number notation in en, Colombian in es.
Write like a person talking, not a report: short sentences, plain verbs, no em or en dashes, no "not X but Y" / "no es X, es Y", no closing line that repeats the point, no words like key, crucial, landscape, underscore; clave, crucial, subraya, destaca, cabe destacar."""
SB_URL = os.environ.get("SUPABASE_URL", "https://nfygddhczgwdurwuzjya.supabase.co")
SB_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
import insight_ml
HIST = None
INSIGHT_LOG = []
def _verify(an, src, b, ev):
    t = _call([{"role": "user", "content": insight_ml.VERIFY + "\n\nANALYSIS:\n" + json.dumps(an, ensure_ascii=False) + "\n\nBRIEF:\n" + json.dumps(b, ensure_ascii=False)
                + "\n\nHISTORICAL EVIDENCE:\n" + (ev or "(none)") + "\n\nSOURCE TEXT:\n" + src[:9000] + "\n\nOutput only the JSON object."}], model=REVIEW_MODEL, kind="review")
    j = _parse(t); return int(j.get("claims") or 0), [u for u in (j.get("unsupported") or []) if isinstance(u, dict) and u.get("text")]
def _shape_ok(j):
    en, es = j.get("en"), j.get("es")
    return isinstance(en, list) and isinstance(es, list) and len(en) == 4 and len(es) == 4 and all(isinstance(x, list) and len(x) == 2 and all(isinstance(y, str) and y.strip() for y in x) for x in en + es)
def make_insight(b):
    IN_INSIGHT[0] = True
    try: return _make_insight(b)
    finally: IN_INSIGHT[0] = False
def _make_insight(b):
    """Pro analysis for a published brief, grounded in SignalPoint's event studies and checked claim by claim.
    Public part (first section free) goes to briefs-live.json; the rest only to Supabase."""
    global HIST
    if not KEY or not SB_KEY or not PRO_ON[0]: return None
    try: src = text_of(get(b["source"]["url"]))[:9000]
    except Exception: return None
    if HIST is None: HIST = insight_ml.load_history() or {}
    keys = insight_ml.match_events(b); ev, pats = insight_ml.evidence(keys, HIST, b.get("region", ""))
    prompt = INSIGHT + "\n\n" + (insight_ml.GROUND.format(ev=ev) if ev else insight_ml.NOGROUND) + "\n\nBRIEF:\n" + json.dumps(b, ensure_ascii=False) + "\n\nSOURCE TEXT:\n" + src
    log = {"id": b["id"], "events": keys, "rounds": []}; INSIGHT_LOG.append(log)
    feedback = ""
    for rnd in range(2):
        if budget_left("draft") < 1 or budget_left("review") < 1 or not money_for_draft():   # an analysis is only published after its claim check
            budget_note("Pro analysis skipped"); log["result"] = "skipped: call budget reached"; return None
        try: j = claude(prompt + feedback)
        except Exception as e: log["result"] = "model error: " + repr(e)[:200]; print("insight model error", repr(e)[:300]); return None
        if not _shape_ok(j): log["rounds"].append({"shape": False}); feedback = "\n\nYour last answer did not have exactly four [heading, paragraph] pairs per language. Follow the format."; continue
        en, es = j["en"], j["es"]
        miss = numbers_supported({"summary": " ".join(p for _, p in en), "es": {"summary": " ".join(p for _, p in es)}}, src + " " + json.dumps(b, ensure_ascii=False) + " " + ev)
        try: n, bad = _verify({"en": en, "es": es}, src, b, ev)
        except Exception as e: n, bad = 0, [{"text": "(checker unavailable)", "why": repr(e)[:80]}]
        log["rounds"].append({"claims": n, "unsupported": bad, "numbers_missing": miss})
        if not miss and not bad: break
        feedback = ("\n\nA checker reviewed your previous analysis. Rewrite it so that every claim is supported. Remove or fix these:\n"
                    + "\n".join("- " + u["text"] + " (" + u.get("why", "") + ")" for u in bad)
                    + ("\nNumbers not found in the source or evidence: " + ", ".join(map(str, miss)) if miss else ""))
    else:
        log["result"] = "rejected"; return None
    log["result"] = "published"
    body = {"p": [{"h": h, "p": t} for h, t in en], "es": {"p": [{"h": h, "p": t} for h, t in es]}}
    req = urllib.request.Request(SB_URL + "/rest/v1/premium_content?on_conflict=id", data=json.dumps({"id": "insight:" + b["id"], "body": body}).encode(), method="POST",
        headers={"apikey": SB_KEY, "Content-Type": "application/json", "Prefer": "resolution=merge-duplicates,return=minimal"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            if r.status >= 300: return None
    except Exception as e:
        print("insight upload failed", repr(e)[:160]); return None
    basis = [{"event": k, "n": HIST["events"][k]["n"], "en": HIST["events"][k]["en"], "es": HIST["events"][k]["es"]} for k in keys if HIST.get("events", {}).get(k)]
    return {"tease": en[0][1], "first": {"h": en[1][0], "p": en[1][1]}, "parts": [h for h, _ in en[2:]], "basis": basis,
            "checked": log["rounds"][-1].get("claims", 0), "_pats": pats,
            "es": {"tease": es[0][1], "first": {"h": es[1][0], "p": es[1][1]}, "parts": [h for h, _ in es[2:]]}}
def _track_add(track, b, ins):
    for p in ins.pop("_pats", []) or []:
        k = (b["id"], p["asset"], p["h"])
        if any((q["id"], q["asset"], q["h"]) == k for q in track.get("open", []) + track.get("closed", [])): continue
        track.setdefault("open", []).append(dict(p, id=b["id"], date=(b.get("eventDate") or datetime.now(timezone.utc).date().isoformat())[:10]))
def _source_urls():
    """id -> source URL of every brief the robot ever drafted (dated run files), to withdraw by source and not only by id."""
    out = {}
    for f in sorted(os.listdir(OUT)) if os.path.isdir(OUT) else []:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", f): continue
        try: d = json.load(open(os.path.join(OUT, f)))
        except Exception: continue
        for a in d.get("audit") or []:
            if isinstance(a, dict) and a.get("id") and a.get("url"): out.setdefault(a["id"], a["url"])
        for b in d.get("briefs") or []:
            if isinstance(b, dict) and b.get("id") and isinstance(b.get("source"), dict): out.setdefault(b["id"], b["source"].get("url"))
    return out
def past_briefs(today):
    """Published briefs that already left the live list (read from the dated run files), for the once-a-period check."""
    lp = os.path.join(OUT, "live", "briefs-live.json"); rp = os.path.join(OUT, "retracted.json")
    live_ids = {b.get("id") for b in ((json.load(open(lp)).get("briefs") or []) if os.path.exists(lp) else [])}
    ret = set(NC.load_retracted(json.load(open(rp)))) if os.path.exists(rp) else set()
    return NC.past_published(OUT, live_ids | ret, today=today)
def lifecycle(live, ret_map, expired, today, report):
    """Withdraw live briefs that repeat a source, and expire the ones whose moment has passed. Visible, never silent:
    each one gets a dated reason in retracted.json or in live["expired"], and a line in the run's audit."""
    now = datetime.now(timezone.utc).date().isoformat(); day = datetime.fromisoformat(today).date()
    src = _source_urls()
    for b in live["briefs"]: src.setdefault(b["id"], b["source"]["url"])
    gone_urls = {NC.norm_url(src[i]): i for i in ret_map if src.get(i)}
    log = report.setdefault("lifecycle", {"withdrawn": [], "expired": [], "possible_duplicates": []})
    first_by_url = {}
    for b in sorted(live["briefs"], key=lambda b: b["id"]):   # oldest id first: the first brief on a source is the one kept
        u = NC.norm_url(b["source"]["url"])
        if b["id"] in ret_map: continue
        if u in gone_urls:
            o = gone_urls[u]
            ret_map[b["id"]] = {"id": b["id"], "date": now, "url": b["source"]["url"],
                "reason": "Same source as a brief that was already withdrawn (%s): one source, one brief." % o,
                "reason_es": "Misma fuente que una nota que ya se había retirado (%s): una fuente, una nota." % o}
        elif u in first_by_url:
            o = first_by_url[u]
            ret_map[b["id"]] = {"id": b["id"], "date": now, "url": b["source"]["url"],
                "reason": "Duplicate: same source as brief %s, which stays published." % o,
                "reason_es": "Duplicada: misma fuente que la nota %s, que sigue publicada." % o}
        else: first_by_url[u] = b["id"]; continue
        log["withdrawn"].append(dict(ret_map[b["id"]]))
    for b in live["briefs"]:
        if b["id"] in ret_map or b["id"] in expired: continue
        x = NC.expiry(b, day)
        if x:
            expired[b["id"]] = {"id": b["id"], "date": now, "kind": x[0], "reason": x[1], "reason_es": x[2]}
            log["expired"].append(expired[b["id"]])
    keep = [b for b in live["briefs"] if b["id"] not in ret_map and b["id"] not in expired]
    # The same monthly or quarterly release as a brief published earlier that already left the live list (Dec 17: November's
    # inflation came back nine days later from another outlet): withdrawn with a visible reason; the first one keeps its page.
    past = past_briefs(today)
    for b in keep:
        d = NC.same_release(b, past)
        if not d: continue
        ret_map[b["id"]] = {"id": b["id"], "date": now, "url": b["source"]["url"],
            "reason": "Duplicate: the same release as brief %s, published earlier (%s)." % (d[0], d[1]),
            "reason_es": "Duplicada: el mismo dato que la nota %s, publicada antes (mismo indicador y periodo)." % d[0]}
        log["withdrawn"].append(dict(ret_map[b["id"]]))
    keep = [b for b in keep if b["id"] not in ret_map]
    # Same event from two outlets. A strong match (same distinctive figure, or same indicator and period, same country) is
    # withdrawn with a visible reason: the earlier brief stays. A looser match (similar titles) is only reported.
    for i, b in enumerate(keep):
        if b["id"] in ret_map: continue
        d = NC.duplicate_of(b, [o for o in keep[i + 1:] if o["id"] not in ret_map])
        if not d or d[1] == "same source URL": continue
        if d[1].startswith(("same distinctive figure", "same indicator and period")):
            gone, stays = (b["id"], d[0]) if b["id"] > d[0] else (d[0], b["id"])
            ret_map[gone] = {"id": gone, "date": now, "url": src.get(gone, ""),
                "reason": "Duplicate: the same event as brief %s, which stays published (%s)." % (stays, d[1]),
                "reason_es": "Duplicada: el mismo hecho que la nota %s, que sigue publicada (%s)." % (stays, d[1].replace("same distinctive figure", "misma cifra").replace("same indicator and period", "mismo indicador y periodo"))}
            log["withdrawn"].append(dict(ret_map[gone]))
        else: log["possible_duplicates"].append({"id": b["id"], "other": d[0], "why": d[1]})
    keep = [b for b in keep if b["id"] not in ret_map]
    live["briefs"] = keep
# Every live story must carry a correct Pro analysis (Martin, 11 Dec 2026: "el robot debe revisar varias veces al día que las
# noticias tengan su respectivo análisis y que sea correcto"). Each run, and a short check run several times a day
# (--insights-only, .github/workflows/insight-check.yml), looks at every live story with no model call: the analysis exists,
# has its free part and its Pro sections in both languages, reads as no buy or sell advice, and its Pro part is stored in
# Supabase. A broken one is taken off and written again (fill_missing), inside the money cap. Each analysis was also checked
# claim by claim against the source by the editor model when it was written (_verify).
ADVICE = re.compile(r"price target|precio objetivo|\b(you should|deber[ií]as) (buy|sell|comprar|vender)\b|\b(buy|sell) (now|the stock|shares)\b|\b(compra|vende) (ya|ahora|la acci[oó]n)\b|\brecomendamos (comprar|vender)\b", re.I)
def insight_problems(ins):
    def txt(x): return isinstance(x, str) and len(x.strip()) >= 20
    def part(x, lang):
        p = []
        if not isinstance(x, dict): return ["no " + lang + " version"]
        if not txt(x.get("tease")): p.append("no free summary (" + lang + ")")
        f = x.get("first") or {}
        if not (isinstance(f, dict) and isinstance(f.get("h"), str) and f["h"].strip() and txt(f.get("p"))): p.append("no free first section (" + lang + ")")
        if not (isinstance(x.get("parts"), list) and len(x["parts"]) == 2 and all(isinstance(h, str) and h.strip() for h in x["parts"])): p.append("Pro sections missing (" + lang + ")")
        return p
    if not isinstance(ins, dict): return ["not an analysis"]
    p = part(ins, "en") + part(ins.get("es"), "es")
    free = " ".join(str(v) for v in (ins.get("tease"), (ins.get("first") or {}).get("p"), (ins.get("es") or {}).get("tease"), ((ins.get("es") or {}).get("first") or {}).get("p")))
    if ADVICE.search(free): p.append("reads like buy or sell advice")
    return p
def sb_stored(ids):
    """The ids whose Pro part is stored in Supabase (premium_content), or None when it cannot be checked (no key, network)."""
    if not SB_KEY or not ids: return None
    q = "(" + ",".join("insight:" + i for i in ids) + ")"
    req = urllib.request.Request(SB_URL + "/rest/v1/premium_content?select=id&id=in." + urllib.parse.quote(q, safe="(),:"), headers={"apikey": SB_KEY, "Authorization": "Bearer " + SB_KEY})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: rows = json.load(r)
        return {str(x.get("id", ""))[len("insight:"):] for x in rows}
    except Exception as e:
        print("Supabase check failed", repr(e)[:160]); return None
def check_insights(live, report):
    ins = live.setdefault("insights", {})
    stored = sb_stored([b["id"] for b in live["briefs"] if b["id"] in ins])
    st = {"checkedAt": datetime.now(timezone.utc).isoformat(), "stories": len(live["briefs"]), "with_analysis": 0, "missing": [], "removed": [], "supabase_checked": stored is not None}
    for b in live["briefs"]:
        i = b["id"]
        if i not in ins: st["missing"].append(i); continue
        why = insight_problems(ins[i]) + (["Pro part not stored in Supabase"] if stored is not None and i not in stored else [])
        # Panel 14 dic: an analysis grounded on a history study that the stricter matcher no longer links to this story
        # (a forecast read as a decision, both directions at once) is withdrawn and rewritten inside the usual money cap.
        old_ev = {x.get("event") for x in (ins[i].get("basis") or []) if isinstance(x, dict)}
        if old_ev and not old_ev <= set(insight_ml.match_events(b)): why.append("history study does not match the story")
        if why: del ins[i]; st["removed"].append({"id": i, "why": why}); st["missing"].append(i)
        else: st["with_analysis"] += 1
    report["insight_status"] = st
    if st["missing"]: print("::warning::%d of %d live stories have no correct Pro analysis yet." % (len(st["missing"]), st["stories"]))
    return st
def fill_missing(live, track):
    """Any live story without its Pro analysis gets it automatically, newest first, a few per run and inside the money cap
    (Martin, 11 Dec 2026: "debería ser automático"). An analysis that fails twice is not paid for again (live["insight_failed"])."""
    if not PRO_ON[0]: return   # Pro analyses paused: nothing is written or paid for
    done_back = 0
    failed = live.setdefault("insight_failed", {})
    for b in live["briefs"]:
        if done_back >= int(os.environ.get("SP_INSIGHT_BACKFILL", "4")): break
        if b["id"] in live["insights"] or failed.get(b["id"], 0) >= 2: continue
        ins = make_insight(b)
        why = (INSIGHT_LOG[-1].get("result") if INSIGHT_LOG and INSIGHT_LOG[-1].get("id") == b["id"] else "") or ""
        if why.startswith("skipped"): break   # no money left this run: try again next run
        done_back += 1
        if ins: _track_add(track, b, ins); live["insights"][b["id"]] = ins; failed.pop(b["id"], None)
        elif SB_KEY: failed[b["id"]] = failed.get(b["id"], 0) + 1
    live["insight_failed"] = {k: v for k, v in failed.items() if k in {x["id"] for x in live["briefs"]}}
def insights_only():
    """Short check run (several times a day): every live story has a correct analysis; missing ones are written within the money cap."""
    if not PRO_ON[0]: print("Pro analyses paused (SP_INSIGHTS=off): nothing to do."); return
    os.makedirs(os.path.join(OUT, "live"), exist_ok=True)
    spend_load(datetime.now(BOGOTA).date().isoformat())
    lp = os.path.join(OUT, "live", "briefs-live.json")
    if not os.path.exists(lp): print("no live file"); return
    live = json.load(open(lp)); report = {}
    tp = os.path.join(OUT, "live", "track.json"); track = json.load(open(tp)) if os.path.exists(tp) else {"open": [], "closed": []}
    before = check_insights(live, report)
    if before["missing"] and KEY: fill_missing(live, track)
    after = check_insights(live, {})   # no change to what was just written; counts what is now in place
    json.dump(track, open(tp, "w"), ensure_ascii=False, indent=1)
    json.dump(live, open(lp, "w"), ensure_ascii=False, indent=1)
    spend_save()
    sp = os.path.join(OUT, "audit-summary.json"); summ = json.load(open(sp)) if os.path.exists(sp) else {"days": {}}
    today = datetime.now(timezone.utc).date().isoformat()
    summ["days"].setdefault(today, {}).setdefault("insight_checks", []).append({"at": before["checkedAt"], "missing_before": len(before["missing"]), "removed": before["removed"],
        "missing_after": len(after["missing"]), "money": spend_summary(), "log": INSIGHT_LOG})
    json.dump(summ, open(sp, "w"), indent=1)
    print("insight check", json.dumps({"stories": after["stories"], "with_analysis": after["with_analysis"], "missing": after["missing"], "removed": before["removed"], "money": spend_summary()}))
def published_at(live, report):
    """When each live story was published, from the daily reports. The morning email uses it to never send the same story
    on two mornings (24 Dec 2026: readers outside Colombia got the same one on 18, 22 and 23 Dec)."""
    ids = {b["id"] for b in live["briefs"]}; out = {k: v for k, v in (live.get("published") or {}).items() if k in ids}
    reps = [report]
    if ids - set(out) - {a.get("id") for a in report.get("audit", []) if a.get("publishedAt")}:
        for p in sorted(f for f in os.listdir(OUT) if re.fullmatch(r"\d{4}-\d\d-\d\d\.json", f))[-20:]:
            try: reps.append(json.load(open(os.path.join(OUT, p))))
            except Exception: pass
    for r in reps:
        for a in r.get("audit") or []:
            if a.get("id") in ids and a.get("publishedAt"): out.setdefault(a["id"], a["publishedAt"])
    return out
def publish(report, today):
    """Automatic publication with self-review: only drafts that passed the gate, the number check and the editor review."""
    os.makedirs(os.path.join(OUT, "live"), exist_ok=True)
    lp = os.path.join(OUT, "live", "briefs-live.json")
    live = json.load(open(lp)) if os.path.exists(lp) else {"briefs": []}
    rp = os.path.join(OUT, "retracted.json")
    ret_map = NC.load_retracted(json.load(open(rp))) if os.path.exists(rp) else {}
    expired = {x["id"]: x for x in live.get("expired") or [] if isinstance(x, dict) and x.get("id")}
    if LIFECYCLE: lifecycle(live, ret_map, expired, today, report)
    retracted = set(ret_map)
    have = {b["id"] for b in live["briefs"]} | {NC.norm_url(b["source"]["url"]) for b in live["briefs"]} | set(expired)
    ok_ids = [a["id"] for a in report.get("audit", []) if a.get("decision") == "publish"]
    byid = {b["id"]: b for b in report["briefs"]}
    added = 0
    prior = sum(1 for a in report.get("audit", []) if a.get("publishedAt"))   # published by earlier runs today
    room = max(0, min(MAX_PUBLISH, DAY_MAX - prior))
    tp = os.path.join(OUT, "live", "track.json"); track = json.load(open(tp)) if os.path.exists(tp) else {"open": [], "closed": []}
    for i in ok_ids:
        b = byid.get(i)
        if not b or i in have or NC.norm_url(b["source"]["url"]) in have or i in retracted: continue
        dup = NC.duplicate_of(b, live["briefs"]) or NC.same_release(b, past_briefs(today))   # also catches two drafts of one story in the same run (the Nov 18 Fed twin)
        if dup:
            for a in report["audit"]:
                if a.get("id") == i and not a.get("publishedAt"): a["decision"] = "hold"; a["duplicate_of"] = {"id": dup[0], "why": dup[1]}
            continue
        if added >= room:   # passed every check but over the run or day limit (always the case when SP_MAX_PUBLISH=0): held, not published
            for a in report["audit"]:
                if a.get("id") == i and not a.get("publishedAt"): a["held"] = "publish limit (SP_MAX_PUBLISH=%d, SP_DAY_MAX=%d)" % (MAX_PUBLISH, DAY_MAX)
            continue
        ins = make_insight(b)
        if SB_KEY and PRO_ON[0] and not ins:   # a story goes live only with its Pro analysis; it waits for the next run (same day) instead
            why = (INSIGHT_LOG[-1].get("result") if INSIGHT_LOG else "") or "no analysis"
            for a in report["audit"]:
                if a.get("id") == i and not a.get("publishedAt"):
                    if not why.startswith("skipped"): a["insight_tries"] = a.get("insight_tries", 0) + 1   # money waits; a failed analysis counts
                    a["held"] = "waiting for its Pro analysis (%s)" % why[:80]
                    if a.get("insight_tries", 0) >= 2: a["decision"] = "hold"; a["held"] = "Pro analysis failed twice"   # stop paying for it
            continue
        live["briefs"].insert(0, b); added += 1; have |= {i, NC.norm_url(b["source"]["url"])}
        if ins: _track_add(track, b, ins); live.setdefault("insights", {})[i] = ins
        for a in report["audit"]:
            if a.get("id") == i: a["publishedAt"] = datetime.now(timezone.utc).isoformat(); a.pop("held", None)
    live["briefs"] = [b for b in live["briefs"] if b["id"] not in retracted][:KEEP_LIVE]
    live["published"] = published_at(live, report)
    keep = {b["id"] for b in live["briefs"]}; live["insights"] = {k: v for k, v in live.get("insights", {}).items() if k in keep}
    check_insights(live, report)
    if MAX_PUBLISH > 0: fill_missing(live, track)
    try: track = insight_ml.score(track)
    except Exception as e: print("track scoring failed", repr(e)[:120])
    json.dump(track, open(tp, "w"), ensure_ascii=False, indent=1)
    live["track"] = dict(track.get("summary", {}), recent=[{k: p[k] for k in ("id", "event", "asset", "h", "dir", "share", "realized", "held", "closedOn")} for p in track.get("closed", [])[-8:]])
    report["insight_checks"] = INSIGHT_LOG
    report["budget"] = {"calls": dict(CALLS), "limits": dict(LIMITS), "max_publish": MAX_PUBLISH, "day_max": DAY_MAX, "fixes": FIXES[0], "tokens": json.loads(json.dumps(TOKENS)), "money": spend_summary(), "hit": list(BUDGET_HIT)}
    spend_save()
    # "retracted" is the list of ids the home page hides (index.html reads it): withdrawn AND expired briefs.
    # Each brief page tells them apart (tools/build_brief_pages.py reads retracted.json and "expired").
    live["expired"] = sorted(expired.values(), key=lambda x: x["id"])
    live["updatedAt"] = datetime.now(timezone.utc).isoformat(); live["retracted"] = sorted(retracted | set(expired))
    json.dump(NC.dump_retracted(ret_map), open(rp, "w"), ensure_ascii=False, indent=1)
    json.dump(live, open(lp, "w"), ensure_ascii=False, indent=1)
    json.dump(report, open(os.path.join(OUT, f"{today}.json"), "w"), ensure_ascii=False, indent=1)
    # running audit summary
    sp = os.path.join(OUT, "audit-summary.json"); summ = json.load(open(sp)) if os.path.exists(sp) else {"days": {}}
    au = report.get("audit", [])
    summ["days"][today] = {"insight_checks": (summ["days"].get(today) or {}).get("insight_checks", []), "insight_status": {k: report.get("insight_status", {}).get(k) for k in ("with_analysis", "missing", "removed")}, "drafted": sum(1 for a in au if a.get("gate") == "pass"), "rejected_by_gate": sum(1 for a in au if a.get("gate") == "fail"),
        "held_by_review": sum(1 for a in au if a.get("decision") == "hold"), "published": sum(1 for a in au if a.get("publishedAt")),
        "held_by_publish_limit": sum(1 for a in au if a.get("held") and not a.get("publishedAt")), "fixed_then_published": sum(1 for a in au if a.get("fixed") and a.get("publishedAt")), "last_run": report["budget"]}
    pub = summ["days"][today]["published"]; summ["days"][today]["short_of_min"] = max(0, DAY_MIN - pub)
    if pub < DAY_MIN: print("::warning::Only %d stories published today (minimum %d)." % (pub, DAY_MIN))
    json.dump(summ, open(sp, "w"), indent=1)
    print("published", added, json.dumps({"feeds": report.get("feeds"), "drafts": len(report["briefs"]), "rejected": len(report["rejected"]), "budget": report["budget"]}))
def selftest():
    """Offline check of the call budget and of SP_MAX_PUBLISH=0. No network, no API key: python3 tools/news_drafts.py --selftest"""
    import tempfile
    # Rule since 9 Dec 2026: every new story carries "what it means for you" (meaning.moves), checked by the editor.
    assert '"meaning"' in SCHEMA and "meaning" in REVIEW, "the meaning rule left the prompts"
    # Panel 14 dic: the dollar is always "depends"; a forecast of cuts is not a cut.
    assert "always has good 0" in SCHEMA and "always \"good\": 0" in REVIEW, "the dollar rule left the prompts"
    assert insight_ml.match_events({"title": "Economists expect smaller rate cuts", "summary": "A survey of analysts says the Banco de la República could cut its rate next year."}) == [], "a forecast matched a central-bank decision"
    assert insight_ml.match_events({"title": "El Banco de la República recortó su tasa a 9 %", "summary": ""}) == ["banrep_cut"], "a real cut stopped matching"
    _m = {"title": "t", "category": "Macro data", "region": "Colombia", "eventDate": "2026-12-08", "evidence": "B", "source": {"name": "x", "url": "https://a.co/x"}, "summary": "s",
          "actors": [{"name": "a", "ticker": "", "impact": "adverse", "reason": "r"}], "watch": [{"text": "w", "due": "", "status": "open", "kind": "observation", "note": "n"}] * 2, "unknowns": ["u", "v"], "tags": ["t"]}
    assert not validate(_m, "2026-12-09")["ok"], "a new story without meaning must be rejected"
    assert validate(dict(_m, meaning={"moves": []}), "2026-12-09")["ok"], "an empty meaning list is allowed"
    _u = dict(_m, meaning={"moves": []}, actors=[{"name": "a", "ticker": "", "impact": "undetermined", "reason": "r"}] * 2)
    assert not validate(_u, "2026-12-09")["ok"], "a story where every actor is undetermined must be rejected"
    assert validate(dict(_u, actors=[_u["actors"][0], dict(_u["actors"][0], impact="mixed")]), "2026-12-09")["ok"], "one clear actor is enough"
    # Dec 17: a dollar row against the title's move is dropped; one that agrees, and other rows, stay.
    _d = dict(_m, title="Colombia's official dollar rate is 3,502.50 pesos, 4.57 pesos lower", es={"title": "El dólar oficial en Colombia es de $3.502,50, bajó $4,57"},
              meaning={"moves": [{"en": "The dollar in pesos", "es": "El dólar en pesos", "dir": 1, "good": 0, "why_en": "w", "why_es": "w"},
                                 {"en": "Loan and card rates", "es": "Tasas", "dir": 1, "good": -1, "why_en": "w", "why_es": "w"}]})
    assert headline_usd_dir(_d) == -1 and drop_contradicting_usd(_d) == ["The dollar in pesos"] and [x["en"] for x in _d["meaning"]["moves"]] == ["Loan and card rates"], "dollar row against the title"
    _d2 = dict(_m, title="The dollar opened Monday at 3,510 pesos", es={"title": "El dólar abrió el lunes en 3.510 pesos"}, meaning={"moves": [{"en": "The dollar in pesos", "es": "El dólar en pesos", "dir": 1, "good": 0, "why_en": "w", "why_es": "w"}]})
    assert headline_usd_dir(_d2) == 0 and drop_contradicting_usd(_d2) == [], "a title with no direction keeps its rows"
    _d3 = dict(_m, title="The dollar fell 16 pesos this week", es={"title": "El dólar bajó 16 pesos en la semana"}, meaning={"moves": [{"en": "The dollar in pesos", "es": "El dólar en pesos", "dir": -1, "good": 0, "why_en": "w", "why_es": "w"}]})
    assert drop_contradicting_usd(_d3) == [], "a row that agrees with the title stays"
    g = globals(); day = datetime.now(timezone.utc).date().isoformat(); sent = []
    mode = {"strict": False, "region": "US"}   # strict: the editor holds every first draft once; region: what the writer returns
    def fake_http(body, kind="draft", model=""):
        sent.append(json.loads(body)["model"]); m = json.loads(body)["messages"][0]["content"]
        if m.startswith(REVIEW):
            if mode["strict"] and '"fixed": true' not in m: return json.dumps({"pass": False, "relevance": 4, "issues": ["actor impact unsupported"]})
            return json.dumps({"pass": True, "relevance": 5, "issues": []})
        n = re.search(r"Headline: T(\d+)", m) or re.search(r"Test brief (alpha|bravo|charlie|delta)", m)
        k = int(n.group(1)) if n.re.pattern.startswith("Headline") else ["alpha", "bravo", "charlie", "delta"].index(n.group(1))
        out = {"title": "Test brief " + ["alpha", "bravo", "charlie", "delta"][k], "region": mode["region"], "eventDate": day, "summary": "Nothing with figures.", "source": {"name": "t", "url": ""}, "es": {"summary": "Nada con cifras."}}
        if FIX in m: out["fixed"] = True
        return json.dumps(out)
    def fake_items(): return [{"feed": "Federal Reserve", "grade": "A", "title": ["T0 inflation", "T1 jobs", "T2 oil", "T3 taxes"][i], "link": "https://example.test/%d" % i, "desc": "", "date": day} for i in range(4)], {}
    g.update(_http=fake_http, items=fake_items, get=lambda url, timeout=40: b"source text", validate=lambda b, today: {"ok": True, "errors": []}, KEY="selftest", SB_KEY="")
    time.sleep = lambda s: None; insight_ml.score = lambda t: t
    def run(draft, rev, pub):
        g["OUT"] = tempfile.mkdtemp(); g["MAX_PUBLISH"] = pub; LIMITS.update(draft=draft, review=rev); CALLS.update(draft=0, review=0); del BUDGET_HIT[:]; del sent[:]
        main()
        rd = lambda f: json.load(open(os.path.join(OUT, f)))
        return rd(day + ".json"), rd("live/briefs-live.json"), rd("audit-summary.json")["days"][day]
    rep, live, summ = run(16, 12, 5)      # normal run: everything fits
    assert len(rep["briefs"]) == 4 and len(live["briefs"]) == 4 and summ["published"] == 4 and not rep["budget"]["hit"], "normal run"
    assert len(sent) == 8 and rep["budget"]["calls"] == {"draft": 4, "review": 4}, "call count"
    rep, live, summ = run(2, 12, 5)       # writing budget of 2: two drafts, both fully checked and published, then a clean stop
    assert len(rep["briefs"]) == 2 and len(live["briefs"]) == 2 and len(sent) == 4 and rep["budget"]["hit"] and summ["last_run"]["hit"], "draft budget"
    rep, live, summ = run(16, 1, 5)       # editor budget of 1: only one draft is written, nothing unreviewed is published
    assert len(rep["briefs"]) == 1 and len(live["briefs"]) == 1 and sent.count(REVIEW_MODEL) == 1 and rep["budget"]["hit"], "review budget"
    rep, live, summ = run(0, 0, 5)        # zero budget: no request at all, files still written
    assert sent == [] and rep["briefs"] == [] and live["briefs"] == [] and rep["budget"]["hit"], "zero budget"
    rep, live, summ = run(16, 12, 0)      # SP_MAX_PUBLISH=0: drafts and audit written, nothing goes live
    assert len(rep["briefs"]) == 4 and live["briefs"] == [] and summ["published"] == 0 and summ["held_by_publish_limit"] == 4, "max publish 0"
    assert all(a.get("held") and not a.get("publishedAt") for a in rep["audit"]), "held marks"
    # 11 Dec 2026: held drafts get one fix and a second review; only the US and Colombia; a day never passes SP_DAY_MAX
    mode["strict"] = True
    rep, live, summ = run(16, 12, 5)      # every first draft held, each fixed once and then published
    assert len(live["briefs"]) == 4 and summ["fixed_then_published"] == 4 and rep["budget"]["fixes"] == 4 and rep["budget"]["calls"] == {"draft": 8, "review": 8}, "fix loop"
    g["MAX_FIXES"] = 2; rep, live, summ = run(16, 12, 5); g["MAX_FIXES"] = 4   # fix limit: two fixed and published, two held
    assert len(live["briefs"]) == 2 and rep["budget"]["fixes"] == 2, "fix limit"
    mode["strict"] = False; mode["region"] = "Japan"
    rep, live, summ = run(16, 12, 5)      # a story about another market is rejected before the editor (no review call)
    assert live["briefs"] == [] and len(rep["rejected"]) == 4 and rep["budget"]["calls"]["review"] == 0, "region"
    mode["region"] = "Colombia"; g["DAY_MAX"] = 3
    rep, live, summ = run(16, 12, 5)      # day cap of 3: the fourth good draft waits
    assert len(live["briefs"]) == 3 and summ["held_by_publish_limit"] == 1 and summ["short_of_min"] == 2, "day max"
    g["DAY_MAX"] = 12
    # money cap (11 Dec 2026): the month's spend can never pass SP_MONTH_USD
    g["MONTH_USD"] = 0.05; rep, live, summ = run(16, 12, 5)   # not even one worst-case draft + review fits: no request at all
    assert sent == [] and live["briefs"] == [] and rep["budget"]["hit"], "money cap stops before any call"
    g["MONTH_USD"] = 45.0
    def costly(body, kind="draft", model=""):   # each answer reports usage, as the real API does
        out = fake_http(body, kind); pin, pout = price(model); SPEND["run"] += (3000 * pin + 2500 * pout) / 1e6; return out
    _now = datetime.now(BOGOTA); cap = 0.3 * days_left(_now.date()) / day_weight(_now.date()) * (1 if _now.hour >= 12 else 2)   # a run limit of US$0.30
    g["_http"] = costly; g["MONTH_USD"] = cap; rep, live, summ = run(16, 12, 5); g["_http"] = fake_http; g["MONTH_USD"] = 45.0
    m = rep["budget"]["money"]
    assert m["today_usd"] <= m["run_limit_usd"] <= 0.31 and 0 < len(live["briefs"]) < 4 and rep["budget"]["hit"], ("money cap mid-run", m)
    sp = json.load(open(os.path.join(OUT, "spend.json")))
    assert abs(sum(sp[day[:7]].values()) - m["today_usd"]) < 1e-6, "spend.json keeps the day's spend"
    assert days_left(datetime(2026, 12, 31).date()) == 1 and days_left(datetime(2026, 12, 26).date()) == 5, "days left (Sat 26 to Thu 31: 0.5+0.5+4)"
    assert day_weight(datetime(2026, 12, 12).date()) == 0.5 and day_weight(datetime(2026, 12, 14).date()) == 1, "weekend counts half"
    # every story goes live with its Pro analysis (11 Dec 2026)
    g["SB_KEY"] = "selftest"; real_mi = g["make_insight"]; real_ta = g["_track_add"]; real_sb = g["sb_stored"]; g["sb_stored"] = lambda ids: None   # no network in the selftest
    g["make_insight"] = lambda b: (INSIGHT_LOG.append({"id": b["id"], "result": "skipped: call budget reached"}), None)[1]
    rep, live, summ = run(16, 12, 5)      # no money left for the analysis: nothing goes live, the stories wait
    assert live["briefs"] == [] and all("waiting for its Pro analysis" in a.get("held", "") and a["decision"] == "publish" for a in rep["audit"]), "waits for analysis"
    g["make_insight"] = lambda b: (INSIGHT_LOG.append({"id": b["id"], "result": "rejected"}), None)[1]
    rep, live, summ = run(16, 12, 5); assert live["briefs"] == [] and all(a.get("insight_tries") == 1 for a in rep["audit"]), "failed analysis counted"
    g["make_insight"] = lambda b: {"tease": "t"}; g["_track_add"] = lambda t, b, i: None
    rep, live, summ = run(16, 12, 5)      # with its analysis every story goes live
    assert len(live["briefs"]) == 4 and len(live["insights"]) == 4, "published with analysis"
    # stories left without analysis are completed automatically; a failing one is tried twice at most
    g["make_insight"] = lambda b: (INSIGHT_LOG.append({"id": b["id"], "result": "rejected"}), None)[1]
    g["OUT"] = tempfile.mkdtemp(); os.makedirs(os.path.join(OUT, "live"))
    json.dump({"briefs": [{"id": "old-%d" % k, "title": "Old %d" % k, "source": {"url": "https://example.test/old%d" % k}} for k in range(2)]}, open(os.path.join(OUT, "live", "briefs-live.json"), "w"))
    tries = []
    g["make_insight"] = lambda b: (tries.append(b["id"]), INSIGHT_LOG.append({"id": b["id"], "result": "rejected"}), None)[2]
    for _ in range(3): CALLS.update(draft=0, review=0); publish({"briefs": [], "audit": [], "rejected": []}, day)
    assert tries.count("old-0") == 2 and tries.count("old-1") == 2, ("failed analysis tried twice at most", tries)
    g["make_insight"] = lambda b: {"tease": "t"}; json.dump({"briefs": [{"id": "new", "title": "New", "source": {"url": "https://example.test/new"}}]}, open(os.path.join(OUT, "live", "briefs-live.json"), "w"))
    publish({"briefs": [], "audit": [], "rejected": []}, day); assert "new" in json.load(open(os.path.join(OUT, "live", "briefs-live.json")))["insights"], "missing analysis completed"
    # the analysis check (11 Dec 2026): present, complete in both languages, no advice, Pro part stored; broken ones are rewritten
    good = {"tease": "A free summary that is long enough.", "first": {"h": "Scenarios", "p": "If rates rise, loan payments tend to rise too."}, "parts": ["Who feels it first", "What would change things"],
            "es": {"tease": "Un resumen gratis bastante largo.", "first": {"h": "Escenarios", "p": "Si las tasas suben, las cuotas suelen subir."}, "parts": ["Quién lo siente primero", "Qué cambiaría las cosas"]}}
    assert insight_problems(good) == [], insight_problems(good)
    assert "Pro sections missing (es)" in insight_problems(dict(good, es=dict(good["es"], parts=[]))), "missing Pro sections"
    assert "no es version" in insight_problems({k: v for k, v in good.items() if k != "es"}), "missing Spanish"
    assert "reads like buy or sell advice" in insight_problems(dict(good, tease="You should buy the stock before the decision, they say.")), "advice"
    assert insight_problems(dict(good, tease="Households keep their purchasing power when prices hold.")) == [], "household is not hold"
    g["SB_KEY"] = ""; assert sb_stored(["a"]) is None, "no key: Supabase not checked"
    g["OUT"] = tempfile.mkdtemp(); os.makedirs(os.path.join(OUT, "live"))
    json.dump({"briefs": [{"id": x, "title": x, "source": {"url": "https://example.test/" + x}} for x in ("ok", "broken", "none")],
               "insights": {"ok": good, "broken": dict(good, parts=[])}}, open(os.path.join(OUT, "live", "briefs-live.json"), "w"))
    g["SB_KEY"] = "selftest"; g["sb_stored"] = lambda ids: set(ids); g["make_insight"] = lambda b: (INSIGHT_LOG.append({"id": b["id"], "result": "published"}), dict(good))[1]
    insights_only()
    lv = json.load(open(os.path.join(OUT, "live", "briefs-live.json"))); ck = json.load(open(os.path.join(OUT, "audit-summary.json")))["days"]
    last = list(ck.values())[-1]["insight_checks"][-1]
    assert set(lv["insights"]) == {"ok", "broken", "none"} and last["missing_before"] == 2 and last["missing_after"] == 0 and last["removed"][0]["id"] == "broken", ("check run", last)
    g["sb_stored"] = lambda ids: {i for i in ids if i != "ok"}   # stored part missing in Supabase: taken off and rewritten
    r = {}; st = check_insights(lv, r); assert st["removed"][0]["why"] == ["Pro part not stored in Supabase"] and "ok" not in lv["insights"], "Supabase check"
    g["sb_stored"] = lambda ids: None
    g["make_insight"] = real_mi; g["SB_KEY"] = ""; g["_track_add"] = real_ta; g["sb_stored"] = real_sb
    # Pro analyses paused: no money kept aside, no analysis written, the story is not held waiting for one
    PRO_ON[0] = False; g["SB_KEY"] = "selftest"
    assert _make_insight({"id": "x", "source": {"url": "u"}}) is None, "paused: no analysis is written"
    lv2 = {"briefs": [{"id": "x"}], "insights": {}}; fill_missing(lv2, {"open": [], "closed": []}); assert lv2["insights"] == {}, "paused: no backfill"
    PRO_ON[0] = True; g["SB_KEY"] = ""
    g["MIN_RELEVANCE"] = 6; rep, live, summ = run(16, 12, 5); g["MIN_RELEVANCE"] = 4   # relevance below the bar: held
    assert live["briefs"] == [] and all(a["decision"] == "hold" for a in rep["audit"]), "relevance bar"
    # writer thinking setting (11 Dec 2026): only the writer on Sonnet 5.5 changes; the editor never does
    g["DRAFT_THINKING"] = "low"
    assert thinking_fields("claude-sonnet-5-5", "draft") == {"output_config": {"effort": "low"}} and thinking_fields("claude-opus-5-5", "review") == {}, "thinking low"
    g["DRAFT_THINKING"] = "off"; assert thinking_fields("claude-sonnet-5-5", "draft") == {"thinking": {"type": "between_tools"}}, "thinking off"
    g["DRAFT_THINKING"] = "low"; IN_INSIGHT[0] = True; assert thinking_fields("claude-sonnet-5-5", "draft") == {}, "the analysis keeps full thinking"; IN_INSIGHT[0] = False
    g["DRAFT_THINKING"] = "default"; assert thinking_fields("claude-sonnet-5-5", "draft") == {}, "thinking default"
    # 11 Dec: a verdict held only for minor points passes; a real issue still holds; today's news comes first
    assert settle({"pass": False, "relevance": 5, "issues": ["Minor: the category 'Other' is too generic."]})["pass"] is True, "minor only passes"
    assert settle({"pass": False, "relevance": 5, "issues": ["Minor: x", "The figure 3.7% is not in the source."]})["pass"] is False, "a real issue holds"
    assert fresh({"date": datetime.now(BOGOTA).date().isoformat()}) and not fresh({"date": "2026-01-01"}), "fresh"
    _t = datetime.now(BOGOTA).date().isoformat()
    q = by_source([{"feed": "Portafolio", "grade": "B", "title": "Old inflación", "desc": "", "date": "2026-01-01"}, {"feed": "Semana (economía)", "grade": "B", "title": "Hoy inflación", "desc": "", "date": _t}])
    assert q[0]["title"] == "Hoy inflación", "today's outlet first"
    _b = {"summary": "On Dec. 11 the dollar opened at 3,531.50 pesos.", "es": {"summary": "El 11 de diciembre el dólar abrió en 3.531,50 pesos; subió 45 pesos."}}
    assert numbers_supported(_b, "abrió en 3.531,50 pesos, 45 pesos más", "2026-12-11") == [], "the publication day is not an invented number"
    assert numbers_supported(_b, "abrió en 3.531,50 pesos, 45 pesos más", "2026-12-10") == ["11"], "another day is still checked"
    assert numbers_supported({"summary": "It rose 11 pesos.", "es": {}}, "subió", "2026-12-11") == ["11"], "11 that is not a date is still checked"
    checks_selftest()
    print("selftest ok")
def checks_selftest():
    """Duplicates, expiry and BLS parsing (tools/news_checks.py), offline."""
    q = [{"feed": "V", "t": i} for i in range(4)] + [{"feed": "P", "t": 9}, {"feed": "L", "t": 8}]
    assert [c["feed"] for c in by_source(q)] == ["P", "L", "V", "V", "V", "V"], "round-robin by source, smaller feed first on ties"
    assert event_key("U.S. International Trade in Goods and Services, October 2026") == event_key("U.S. International Trade in Goods and Services"), "same release"
    assert house("CNBC Economy") == house("CNBC Finance") == "CNBC" and house("NPR Business") == "NPR", "one outlet"
    assert off_topic({"feed": "La República", "title": "La economía uruguaya continúa estancada", "desc": ""}) and not off_topic({"feed": "La República", "title": "Chile y Colombia firman acuerdo", "desc": ""}), "other country"
    assert same_figure("Inflación en 6,62% le pone luces a alza del mínimo", {"title": "Colombia inflation rises to 6.62%", "es": {"title": "La inflación sube a 6,62 %"}}), "same figure"
    assert not same_figure("Dólar cierra en $3.490", {"title": "Inflation 6.62%"}), "different figure"
    _a = {"id": "2026-12-08-a", "title": "Colombia annual inflation rises to 6.62% in November, DANE reports", "eventDate": "2026-12-08", "region": "Colombia", "source": {"url": "https://a.co/1"}}
    _b = {"id": "2026-12-08-b", "title": "Colombia's annual inflation rose to 6.62% in November, led by food and rent", "eventDate": "2026-12-08", "region": "Colombia", "source": {"url": "https://b.co/2"}}
    _c = {"id": "2026-12-08-c", "title": "Colombian exports grew 4.1% in October, DANE says", "eventDate": "2026-12-08", "region": "Colombia", "source": {"url": "https://c.co/3"}}
    assert NC.duplicate_of(_a, [_b])[1].startswith("same distinctive figure") and NC.duplicate_of(_a, [_c]) is None, "one event, two outlets"
    _ret, _live, _rep = {}, {"briefs": [_a, _b, _c]}, {}
    _g = globals(); _src = _g["_source_urls"]; _g["_source_urls"] = lambda: {}
    try: lifecycle(_live, _ret, {}, "2026-12-09", _rep)
    finally: _g["_source_urls"] = _src
    assert list(_ret) == ["2026-12-08-b"] and [b["id"] for b in _live["briefs"]] == ["2026-12-08-a", "2026-12-08-c"], "the later twin is withdrawn, the first stays"
    h, r = first_run([{"feed": "NPR Business", "title": "Jobs report", "desc": ""}, {"feed": "El Colombiano", "title": "Inflación sube", "desc": ""}, {"feed": "NPR Economy", "title": "Rent rises", "desc": ""}, {"feed": "CNBC Finance", "title": "Mortgage rates", "desc": ""}], 4)
    assert [c["feed"] for c in h] == ["NPR Business", "El Colombiano", "CNBC Finance"] and [c["feed"] for c in r] == ["NPR Economy"], "one outlet per run"
    h, r = first_run([{"feed": "El Colombiano", "title": "Dólar abrió a la baja", "desc": ""}, {"feed": "Valora Analitik", "title": "Dólar tendría presión en 2027", "desc": ""}, {"feed": "NPR Business", "title": "How 23/5 stock trading could change the markets", "desc": ""}, {"feed": "Portafolio", "title": "Inflación: los gastos detrás", "desc": ""}], 6)
    assert [c["feed"] for c in h] == ["El Colombiano", "Portafolio"], "one topic per run; US filler waits"   # dollar, then prices
    o = by_source([{"feed": "Valora Analitik", "grade": "B"}, {"feed": "Bloomberg Línea", "grade": "B"}, {"feed": "US Bureau of Labor Statistics", "grade": "A"}], {"Valora Analitik": 20})
    assert [c["feed"] for c in o] == ["US Bureau of Labor Statistics", "Bloomberg Línea", "Valora Analitik"], "least-shown outlet first"
    h, r = first_run([{"feed": "CBS MoneyWatch", "title": "Is the Fed likely to raise interest rates?", "desc": ""}, {"feed": "CBS MoneyWatch", "title": "War has cost the typical household $2,340 in prices", "desc": ""}, {"feed": "Bloomberg Línea", "title": "S&P 500 cae con la Fed en la mira", "desc": ""}], 6)
    assert [c["title"][:6] for c in h] == ["Is the"], "one per outlet, no exceptions; the Fed is one topic across markets"
    h, r = first_run([{"feed": "US Bureau of Economic Analysis", "grade": "A", "title": "U.S. International Trade in Goods and Services", "desc": ""}], 6)
    assert h == [], "official data that does not touch a household waits"
    h, r = first_run([{"feed": "Portafolio", "title": "Dólar sube", "desc": ""}], 6, [("dollar:co", "Dólar abrió la semana a la baja")])
    assert len(h) == 1, "a second story on a topic published today is fine"
    h, r = first_run([{"feed": "Portafolio", "title": "Dólar sube", "desc": ""}], 6, [("dollar:co", "a"), ("dollar:co", "b")])
    assert h == [], "a third is not"
    h, r = first_run([{"feed": "Semana", "title": "El dólar abre a la baja; expectativa por el dato de inflación", "desc": ""}], 6, [("dollar:co", "Dólar abrió la semana a la baja: el mercado espera el dato de inflación")])
    assert h == [], "the same news told again in the afternoon"
    h, r = first_run([{"feed": "Valora Analitik", "title": "Los planes de Kapital tras US$150 millones en crédito", "desc": ""}], 6)
    assert h == [], "company news with one money word and no topic waits"
    h, r = first_run([{"feed": "CBS MoneyWatch", "title": "Is the Fed likely to raise interest rates?", "desc": ""}, {"feed": "CNBC Economy", "title": "Fed survey: inflation worries point to another hike", "desc": ""}], 6)
    assert len(h) == 1, "a Fed story that mentions inflation is still the Fed"
    h, r = first_run([{"feed": "Bloomberg Línea", "title": "S&P 500 cae con la Fed en la mira", "desc": ""}], 6)
    assert h == [], "Wall Street does not fill the Colombian half"
    assert house("Bloomberg Línea (economía)") == house("Bloomberg Línea") and house("The Guardian (US business)") == "The Guardian", "sections are one outlet"
    h, r = first_run([{"feed": "CBS MoneyWatch", "title": "Only half of U.S. workers can cover their basic needs, study finds", "desc": ""}, {"feed": "Bloomberg Línea (economía)", "title": "Los CDT ganan terreno en Colombia", "desc": ""}], 6)
    assert len(h) == 2, "basic needs and savings touch the household"
    h, r = first_run([{"feed": "The Guardian (US business)", "title": "Gen Z opt for cheaper dates in time of high inflation", "desc": ""}, {"feed": "Portafolio", "title": "Hacer mercado y pagar arriendo: los gastos detrás del repunte de la inflación", "desc": ""}], 6)
    assert len(h) == 2, "prices in the US and prices in Colombia are two topics"
    assert SKIP.search("Going out? In this economy? Gen Z opt for cheaper dates in time of high inflation"), "lifestyle pieces are not news"
    h, r = first_run([{"feed": "Valora Analitik", "title": "Dólar sube", "desc": ""}], 6, [], {"Valora Analitik": 2})
    assert h == [], "two stories a day per outlet at most"
    assert off_topic({"feed": "CNBC Economy", "title": "Peterson: Why this could be the last boring Fed meeting", "desc": ""}) and not off_topic({"feed": "Valora Analitik", "title": "Villar: el salario mínimo debe subir", "desc": ""}), "columns"
    assert SKIP.search("JPMorgan ve un 2027 difícil: los países y acciones que prefiere"), "buy-advice style"
    assert opinion_piece({"link": "https://www.larepublica.co/analisis/juan-pablo-lievano-vegalara-2858000/la-eterna-discordia", "title": "La eterna discordia decembrina por el salario mínimo", "desc": ""}), "a column under /analisis/ is opinion"
    assert not opinion_piece({"link": "https://www.larepublica.co/economia/inflacion-noviembre", "title": "La inflación subió a 6,62 %", "desc": ""}), "a news story is not opinion"
    q2 = [{"feed": "CNBC Economy"}, {"feed": "CNBC Finance"}, {"feed": "NPR Business"}]
    assert [c["feed"] for c in by_source(q2)] == ["NPR Business", "CNBC Economy", "CNBC Finance"], "outlets rotate"
    assert COLOMBIA_ANGLE.search("Dólar en Colombia sube") and not COLOMBIA_ANGLE.search("Dólar en Argentina: expertos advierten"), "latam filter"
    assert set(jargon({"title": "Markets price in a Fed hike; tightening ahead", "es": {"title": "Los mercados descuentan un alza; recortes en 2S de 2027"}})) == {"price in", "tightening", "descuentan", "2S"}, "jargon"
    assert jargon({"title": "Colombia's inflation rises to 6.62% in November, DANE says", "es": {"title": "La inflación en Colombia sube a 6,62 % en noviembre, según el DANE"}}) == [], "plain title"
    from datetime import date
    d = lambda s: date.fromisoformat(s)
    fed = {"id": "2026-11-18-fed-releases-minutes-of-the-october-27-28-2026-f", "title": "Fed releases minutes of the October 27-28, 2026 FOMC meeting", "region": "US", "eventDate": "2026-11-18",
           "source": {"url": "https://www.federalreserve.gov/newsevents/pressreleases/monetary20261118a.htm"}}
    twin = dict(fed, id="2026-11-18-fed-releases-minutes-of-october-27-28-2026-fomc-", title="Fed releases minutes of October 27-28, 2026 FOMC meeting")
    assert NC.duplicate_of(twin, [fed])[1] == "same source URL", "same URL"
    assert NC.duplicate_of(dict(twin, source={"url": "https://www.federalreserve.gov/newsevents/pressreleases/monetary20261118a.htm?utm_source=x"}), [fed]), "tracking params"
    pce1 = {"id": "a", "title": "US PCE inflation rose to 3.8% in October; core at 3.3%", "region": "US", "eventDate": "2026-11-25", "source": {"url": "https://www.cnbc.com/x"}}
    pce2 = {"id": "b", "title": "US personal income up 0.7% in October; PCE prices rise", "region": "US", "eventDate": "2026-11-25", "source": {"url": "https://www.bea.gov/y"}}
    assert NC.duplicate_of(pce1, [pce2]), "same indicator, same month"
    cpi_sep = dict(pce2, title="US personal income up 0.4% in September", id="c")
    assert not NC.duplicate_of(pce1, [cpi_sep]), "different month is a different story"
    jobs = {"id": "j", "title": "US payrolls fell 6,000 in November versus 86,000", "region": "US", "eventDate": "2026-12-04", "source": {"url": "https://www.cnbc.com/j"}}
    bls = {"title": "The Employment Situation: November 2026 (BLS data)", "link": "https://www.bls.gov/news.release/empsit.nr0.htm#2026-11", "date": "2026-12-07"}
    adp = {"id": "p", "title": "ADP: US private employers added 76,000 jobs in November", "region": "US", "eventDate": "2026-12-02", "source": {"url": "https://www.cnbc.com/p"}}
    assert NC.duplicate_of(bls, [jobs]) and not NC.duplicate_of(adp, [jobs]), "BLS candidate vs live jobs brief; ADP is not payrolls"
    E = lambda t, ev, today, **k: NC.expiry(dict({"title": t, "eventDate": ev, "source": {"url": ""}}, **k), d(today))
    assert E("Dollar opens at COP 3,534 in Colombia", "2026-11-26", "2026-11-27")[0] == "quote" and not E("Dollar opens at COP 3,534 in Colombia", "2026-11-26", "2026-11-26"), "one-day quote"
    assert not E("Colombian peso closes at COP 3,303", "2026-11-20", "2026-11-22"), "Friday close still current on the weekend"
    assert E("MSCI Colcap falls 6.24% in the week to Nov 20", "2026-11-20", "2026-11-27")[0] == "weekly" and not E("MSCI Colcap falls 6.24% in the week to Nov 20", "2026-11-20", "2026-11-26"), "weekly"
    assert E("Colombia's October usury cap: 28.59%", "2026-11-17", "2026-12-07")[0] == "month" and not E("Colombia's December usury cap", "2026-11-28", "2026-12-07"), "usury month"
    W = [{"due": "2026-12-01"}, {"due": "2026-12-04"}]
    assert E("Something", "2026-12-01", "2026-12-11", watch=W)[0] == "watch" and not E("Something", "2026-12-01", "2026-12-08", watch=W) and not E("Something", "2026-12-01", "2027-01-01", watch=W + [{"due": ""}]), "watch dates"
    assert E("Stocks fall after strong jobs report", "2026-12-04", "2026-12-07")[0] == "move", "a one-day move is not a pre-market note"
    assert E("Asian and European stocks rise as AI shares rebound", "2026-11-27", "2026-11-30", source={"url": "https://www.valoraanalitik.com/premercado-x"})[0] == "premarket", "pre-market by its source"
    assert not E("Stocks fall in the week to Dec 4", "2026-12-04", "2026-12-07"), "a weekly summary lasts a week"
    q1 = {"id": "d1", "title": "Dollar opens at COP 3,534 in Colombia", "region": "Colombia", "eventDate": "2026-11-26", "source": {"url": "https://x.test/1"}}
    q2 = {"title": "Dollar opens at COP 3,520 in Colombia", "link": "https://x.test/2", "date": "2026-11-27"}
    assert not NC.duplicate_of(q2, [q1]), "next day's quote is a new story"
    assert NC.duplicate_of(dict(q2, date="2026-11-26", title="Dollar opens at COP 3,534 in Colombia's market"), [q1]), "same day, same figure: duplicate"
    assert E("Dollar opens at COP 3,534 in Colombia", "2026-12-01", "2026-12-02")[0] == "quote" and not E("Something", "2026-12-01", "2026-12-09", watch=W), "prices go next day, other stories stay 10 days"
    assert not E("Banrep's Acosta says 2027 minimum wage rise should track inflation", "2026-11-27", "2027-01-01"), "ordinary brief does not expire"
    row = lambda y, m, v, f=(): {"year": str(y), "period": "M%02d" % m, "value": str(v), "footnotes": [{"text": t} for t in f]}
    api = {"status": "REQUEST_SUCCEEDED", "Results": {"series": [
        {"seriesID": "CES0000000001", "data": [row(2026, 11, 159209, ["preliminary"]), row(2026, 10, 159215)]},
        {"seriesID": "LNS14000000", "data": [row(2026, 11, 4.0), row(2026, 10, 4.1)]},
        {"seriesID": "CUSR0000SA0", "data": [row(2026, 10, 337.476), row(2026, 9, 336.298)]}]}}
    it = NC.bls_items(d("2026-12-07"), NC.bls_fetch(d("2026-12-07"), post=lambda body: api))
    assert [x["link"] for x in it] == ["https://www.bls.gov/news.release/empsit.nr0.htm#2026-11"], "only last month's release is news"
    assert "a change of -6 thousand" in it[0]["src"] and "4.0% in November 2026" in it[0]["src"], it[0]["src"]
    _h = {"events": {"fed_hike": {"en": "Fed hike", "es": "Alza de la Fed", "n": 41, "first": "2000", "last": "2023", "assets": {
        "usdcop": {"en": "Dollar in pesos", "es": "Dólar en pesos", "h": {"5": {"up": 20, "n": 41, "base": 50, "med": -0.03}}},
        "sp500": {"en": "S&P 500", "es": "S&P 500", "h": {"5": {"up": 22, "n": 41, "base": 54, "med": 0.1}}}}}}}
    assert "pesos" not in insight_ml.evidence(["fed_hike"], _h, "US")[0] and "S&P 500" in insight_ml.evidence(["fed_hike"], _h, "US / Global")[0], "US story: no peso statistics"
    assert "pesos" in insight_ml.evidence(["fed_hike"], _h, "Colombia")[0], "Colombian story keeps the peso"
    # Dec 7-8: three outlets told Colombia's November inflation (6.62 %); two were drafted on different days (two model calls)
    i1 = {"id": "i1", "title": "Colombia's annual inflation hits 6.62% in November, Dane says, before central bank meeting", "region": "Colombia", "eventDate": "2026-12-07", "source": {"url": "https://www.portafolio.co/a"}}
    i2 = {"title": "Colombia annual inflation rises to 6.62% in November, from 6.30% in October, DANE reports", "link": "https://www.valoraanalitik.com/b", "date": "2026-12-08"}
    assert NC.duplicate_of(i2, [i1]) and "cpi" in NC.duplicate_of(i2, [i1])[1], "same inflation print, next day, other outlet"
    assert not NC.duplicate_of(dict(i2, title="Colombia annual inflation rises to 6.62% in December"), [i1]), "next month's inflation is new"
    assert not NC.duplicate_of({"title": "Banrep raises its rate to 9.75% after annual inflation hits 6.62%", "link": "https://x.test/r", "date": "2026-12-08"}, [i1]), "the rate decision is its own story"
    assert not NC.topic_keys("Banrep raises its rate to 9.75% after annual inflation hits 6.62% in November", "co"), "a rate decision is not the inflation release"
    # Dec 17: the same release nine days later, after the first brief left the live list
    i3 = {"id": "i3", "title": "Colombia's inflation rose to 6.62% in November, above the central bank's 4% ceiling", "region": "Colombia", "eventDate": "2026-12-17", "source": {"url": "https://www.bloomberglinea.com/c"}}
    assert NC.duplicate_of(i3, [i1]) is None and NC.same_release(i3, [i1])[0] == "i1", "same release after the 4-day window"
    assert NC.same_release(dict(i3, title="Colombia's inflation rose to 6.9% in December"), [i1]) is None, "next month is new"
    assert NC.same_release(dict(i3, region="US", title="US inflation rose to 3.1% in November"), [i1]) is None, "other country"
    assert NC.same_release({"title": "Banrep raises its rate to 9.75% after annual inflation hits 6.62% in November", "link": "x", "date": "2026-12-17"}, [i1]) is None, "a rate decision is not the release"
    assert NC.same_release(dict(i3, eventDate="2027-11-20"), [i1]) is None, "November next year is new"
    import tempfile
    with tempfile.TemporaryDirectory() as _t:
        json.dump({"audit": [{"id": "i1", "publishedAt": "2026-12-08T00:41:34"}, {"id": "h1", "decision": "hold"}], "briefs": [i1, dict(i1, id="h1")]}, open(os.path.join(_t, "2026-12-08.json"), "w"))
        assert [b["id"] for b in NC.past_published(_t, set(), today="2026-12-17")] == ["i1"], "only published briefs"
        assert NC.past_published(_t, {"i1"}, today="2026-12-17") == [], "live or withdrawn ones are skipped"
    rm = NC.load_retracted(["x-old", {"id": "y", "reason": "r"}]); assert NC.dump_retracted(rm) == ["x-old", {"id": "y", "reason": "r"}], "retracted.json round trip"
if __name__ == "__main__":
    if "--selftest" in sys.argv: selftest()
    elif "--insights-only" in sys.argv: insights_only()
    else: main()
