"""Read the official release calendars every night, so the site's Calendar never depends on a story mentioning a date.

Writes OUT_DIR/calendar-official.json: one entry per release day, worded so the site's calendar rules (S19T in index.html,
ported in tools/build_ics.py) file it under its fixed topic. The site and the phone feeds read it next to the stories.

Sources (each one read directly from the agency that sets the date):
  - Federal Reserve, FOMC meeting calendar (federalreserve.gov): the decision is announced on the meeting's last day.
  - US Bureau of Economic Analysis, release calendar file (bea.gov): GDP and Personal Income and Outlays (PCE).
  - DANE, calendario de publicaciones (dane.gov.co), this month and the next two: IPC, mercado laboral (GEIH), PIB.
  - US Bureau of Labor Statistics, release calendar file (bls.gov): CPI and the jobs report, if the site lets the robot in.
  - Banco de la República, board calendar (banrep.gov.co): if the site lets the robot in.
A source that fails tonight keeps its future dates from the last good file (--prev), so one refusal never empties the Calendar.
Nothing here gets around a site's protection: a refused page is logged and skipped.

Standard library only. No AI calls, no personal data.

Usage:
  python3 tools/fetch_calendar.py OUT_DIR [--prev calendar-official.json] [--today YYYY-MM-DD]
  python3 tools/fetch_calendar.py --selftest
"""
import argparse, html, json, os, re, sys, urllib.request
from datetime import date, timedelta

UA = {"User-Agent": "Mozilla/5.0 (SignalPoint research; github.com/martinfgaleano-crypto/signalpoint)"}
HORIZON = 150  # days ahead kept in the file; the site shows 60
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]

# What each kind of release is called in the file. The English text is what the calendar rules read; it must keep matching
# the topic regexes (checked by --selftest against tools/build_ics.py).
KIND = {
    "fed":    ("us", "The Fed's rate decision", "La decisión de tasas de la Fed",
               "Federal Reserve, FOMC meeting calendar", "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"),
    "usgdp":  ("us", "BEA's GDP release", "El BEA publica el PIB de EE. UU.",
               "US Bureau of Economic Analysis, release schedule", "https://www.bea.gov/news/schedule"),
    "pce":    ("us", "BEA's Personal Income and Outlays release", "El BEA publica ingresos y gastos personales (PCE)",
               "US Bureau of Economic Analysis, release schedule", "https://www.bea.gov/news/schedule"),
    "inflation": ("us", "US CPI release", "Sale el CPI de EE. UU.",
               "US Bureau of Labor Statistics, release calendar", "https://www.bls.gov/schedule/news_release/cpi.htm"),
    "jobs":   ("us", "US jobs report", "Sale el informe de empleo de EE. UU.",
               "US Bureau of Labor Statistics, release calendar", "https://www.bls.gov/schedule/news_release/empsit.htm"),
    "cocpi":  ("co", "Colombia CPI release", "El DANE publica la inflación (IPC)",
               "DANE, calendario de publicaciones", "https://www.dane.gov.co/index.php/calendario"),
    "cojobs": ("co", "Colombia unemployment release", "El DANE publica el desempleo (mercado laboral)",
               "DANE, calendario de publicaciones", "https://www.dane.gov.co/index.php/calendario"),
    "cogdp":  ("co", "Colombia GDP release", "El DANE publica el PIB",
               "DANE, calendario de publicaciones", "https://www.dane.gov.co/index.php/calendario"),
    "colombia": ("co", "Banco de la República's rate decision", "La decisión de tasas del Banco de la República",
               "Banco de la República, Junta Directiva", "https://www.banrep.gov.co/es/calendario-junta-directiva"),
}


def get(url, timeout=45):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def text(page):
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", page, flags=re.S)))


def fed(page):
    """FOMC meetings by year ("2027 FOMC Meetings January 26-27 March 16-17* ..."): the decision is on the last day."""
    out, t = [], text(page)
    for m in re.finditer(r"(20\d\d) FOMC Meetings(.*?)(?=20\d\d FOMC Meetings|$)", t):
        year = int(m.group(1))
        for mm in re.finditer(r"\b(" + "|".join(MONTHS) + r")(?:/(" + "|".join(MONTHS) + r"))? (\d{1,2})-(\d{1,2})\*?(?!\d|,? 20\d\d)", m.group(2)[:1500]):
            mon = MONTHS.index(mm.group(2) or mm.group(1)) + 1
            try: out.append(("fed", date(year, mon, int(mm.group(4)))))
            except ValueError: pass
    return out


def ics_events(page):
    for ev in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", page.replace("\r\n ", "").replace("\n ", ""), re.S):
        d = re.search(r"DTSTART[^:\n]*:(\d{8})", ev)
        s = re.search(r"SUMMARY[^:\n]*:(.*)", ev)
        if d and s:
            yield date(int(d.group(1)[:4]), int(d.group(1)[4:6]), int(d.group(1)[6:])), s.group(1).replace("\\,", ",").strip()


def bea(page):
    out = []
    for d, s in ics_events(page):
        if re.match(r"GDP \((Advance|Second|Third) Estimate\)", s): out.append(("usgdp", d))
        elif re.match(r"Personal Income and Outlays", s): out.append(("pce", d))
    return out


def bls(page):
    out = []
    for d, s in ics_events(page):
        if re.match(r"Consumer Price Index\b", s): out.append(("inflation", d))
        elif re.match(r"(The )?Employment Situation\b", s): out.append(("jobs", d))
    return out


def dane(page):
    out = []
    for y, m, d, slug in re.findall(r"icalrepeat\.detail/(\d{4})/(\d\d)/(\d\d)/\d+/-/([a-z0-9-]+)", page):
        k = ("cocpi" if slug == "indice-de-precios-al-consumidor-ipc" else "cojobs" if slug == "mercado-laboral-geih"
             else "cogdp" if slug == "producto-interno-bruto-pib" else None)
        if k: out.append((k, date(int(y), int(m), int(d))))
    return out


def banrep(page):
    """Board decision days listed on the board calendar page (Spanish dates, e.g. "29 de enero de 2027")."""
    if "Radware" in page or "CAPTCHA" in page: raise RuntimeError("the site asked for a CAPTCHA; skipped")
    meses = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
    out = []
    for d, mes, y in re.findall(r"\b(\d{1,2}) de (" + "|".join(meses) + r") de (20\d\d)\b", text(page), re.I):
        try: out.append(("colombia", date(int(y), meses.index(mes.lower()) + 1, int(d))))
        except ValueError: pass
    return out


def sources(today):
    months = [(today.replace(day=1) + timedelta(days=32 * i)).replace(day=1) for i in range(3)]
    return [
        ("fed", ["https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"], fed),
        ("bea", ["https://www.bea.gov/news/schedule/ics/online-calendar-subscription.ics"], bea),
        ("dane", ["https://www.dane.gov.co/index.php/calendario/month.calendar/%d/%02d/-" % (m.year, m.month) for m in months], dane),
        ("bls", ["https://www.bls.gov/schedule/news_release/bls.ics"], bls),
        ("banrep", ["https://www.banrep.gov.co/es/calendario-junta-directiva"], banrep),
    ]


def entry(kind, d, src):
    cc, en, es, name, url = KIND[kind]
    return {"id": "official-%s-%s" % (kind, d.isoformat()), "kind": kind, "cc": cc, "due": d.isoformat(),
            "en": en, "es": es, "from": src, "source": {"name": name, "url": url}}


def build(today, prev=None, fetch=get):
    events, log = {}, {}
    for src, urls, parse in sources(today):
        try:
            found = []
            for u in urls: found += parse(fetch(u))
            found = [(k, d) for k, d in found if today <= d <= today + timedelta(days=HORIZON)]
            log[src] = {"ok": True, "dates": len(found)}
            for k, d in found: events[(k, d.isoformat())] = entry(k, d, src)
        except Exception as e:
            log[src] = {"ok": False, "error": repr(e)[:200]}
            kept = [x for x in (prev or {}).get("events", []) if x.get("from") == src and x.get("due", "") >= today.isoformat()]
            log[src]["kept_from_last_night"] = len(kept)
            for x in kept: events[(x["kind"], x["due"])] = x
    return {"asOf": today.isoformat(), "log": log, "events": sorted(events.values(), key=lambda x: (x["due"], x["kind"]))}


def selftest():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import build_ics
    today = date(2026, 12, 21)
    pages = {
        "fomccalendars": "<p>2026 FOMC Meetings January 27-28 December 8-9*</p><p>2027 FOMC Meetings January 26-27 March 16-17* April 27-28 Note: A two-day meeting is scheduled for January 25-26, 2028.</p>",
        "bea.gov": "BEGIN:VEVENT\nDTSTART;VALUE=DATE:20261223\nSUMMARY:GDP (Third Estimate)\\, Industries\\, 3rd Quarter 2026\nEND:VEVENT\n"
                   "BEGIN:VEVENT\nDTSTART;VALUE=DATE:20261223\nSUMMARY:Personal Income and Outlays\\, November 2026\nEND:VEVENT\n"
                   "BEGIN:VEVENT\nDTSTART;VALUE=DATE:20270128\nSUMMARY:GDP by County\\, 2026\nEND:VEVENT\n",
        "dane.gov.co": "<a href='/index.php/calendario/icalrepeat.detail/2026/12/31/1/-/mercado-laboral-geih'></a>"
                       "<a href='/index.php/calendario/icalrepeat.detail/2027/01/08/2/-/indice-de-precios-al-consumidor-ipc'></a>"
                       "<a href='/index.php/calendario/icalrepeat.detail/2027/01/15/3/-/geih-mercado-laboral-de-la-juventud'></a>",
        "bls.gov": None, "banrep": "<title>Radware Block Page</title>",
    }
    def fake(u):
        for k, v in pages.items():
            if k in u:
                if v is None: raise OSError("HTTP Error 403: Forbidden")
                return v
        raise OSError("unknown " + u)
    prev = {"events": [entry("inflation", date(2027, 1, 13), "bls"), entry("inflation", date(2026, 12, 10), "bls")]}
    out = build(today, prev, fake)
    got = [(x["kind"], x["due"]) for x in out["events"]]
    want = [("pce", "2026-12-23"), ("usgdp", "2026-12-23"), ("cojobs", "2026-12-31"), ("cocpi", "2027-01-08"),
            ("inflation", "2027-01-13"), ("fed", "2027-01-27"), ("fed", "2027-03-17"), ("fed", "2027-04-28")]
    assert got == want, got
    assert out["log"]["bls"]["kept_from_last_night"] == 1 and not out["log"]["banrep"]["ok"], out["log"]
    # Every wording must land in its topic under the shared calendar rules.
    topics = {t["id"] for t in build_ics.S19T}
    for k, (cc, en, *_rest) in KIND.items():
        b = {"id": "x", "region": "Colombia" if cc == "co" else "US", "source": {"url": KIND[k][4]}, "watch": [{"text": en, "due": "2027-01-29"}]}
        t = build_ics.topic_of(build_ics.checkpoints([b])[0])
        assert k in topics and t and t["id"] == k, (k, en, t and t["id"])
    print("fetch_calendar selftest: ok (%d dates, every wording files under its topic)" % len(got))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?")
    ap.add_argument("--prev")
    ap.add_argument("--today")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest: return selftest()
    today = date.fromisoformat(a.today) if a.today else date.today()
    prev = None
    if a.prev and os.path.exists(a.prev):
        try: prev = json.load(open(a.prev))
        except Exception: prev = None
    out = build(today, prev)
    os.makedirs(a.out, exist_ok=True)
    json.dump(out, open(os.path.join(a.out, "calendar-official.json"), "w"), ensure_ascii=False, indent=1)
    print(json.dumps(out["log"]), len(out["events"]), "dates")


if __name__ == "__main__":
    main()
