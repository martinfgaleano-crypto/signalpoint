"""Build markets-live.json: the latest daily series for the board's markets, from the files fetch_history.py downloaded.
Only sources that match each market's named source are used. A market is left out (the site keeps its last reviewed data)
if its data is stale, too short, or has an implausible jump."""
import csv, json, sys, os, time
from datetime import date, timedelta
D = sys.argv[1] if len(sys.argv) > 1 else "out"
N = 12
def fred(name):
    p = os.path.join(D, f"fred_{name}.csv")
    if not os.path.exists(p): return []
    out = []
    for r in csv.DictReader(open(p)):
        k = [c for c in r if c != "observation_date"][0]
        if r[k] not in ("", "."): out.append((r["observation_date"], float(r[k])))
    return out
def trm():
    p = os.path.join(D, "trm.csv")
    if not os.path.exists(p): return []
    rows = sorted({r["vigenciadesde"][:10]: float(r["valor"]) for r in csv.DictReader(open(p))}.items())
    out = []
    for d, v in rows:   # weekday rates always; a weekend date only when it carries a new rate (as on the board)
        if date.fromisoformat(d).weekday() < 5 or not out or out[-1][1] != v: out.append((d, v))
    return out
SRC = {
  "sp500": (fred("SP500"), 2, 0.12, {"name": "S&P Dow Jones Indices, via FRED (series SP500)", "url": "https://fred.stlouisfed.org/series/SP500"}),
  "nasdaq": (fred("NASDAQCOM"), 2, 0.15, {"name": "Nasdaq, Inc., via FRED (series NASDAQCOM)", "url": "https://fred.stlouisfed.org/series/NASDAQCOM"}),
  "dow": (fred("DJIA"), 2, 0.12, {"name": "S&P Dow Jones Indices, via FRED (series DJIA)", "url": "https://fred.stlouisfed.org/series/DJIA"}),
  "us2y": (fred("DGS2"), 2, 0.6, {"name": "US Treasury constant-maturity yields, via FRED (series DGS2)", "url": "https://fred.stlouisfed.org/series/DGS2"}),
  "us10y": (fred("DGS10"), 2, 0.6, {"name": "US Treasury constant-maturity yields, via FRED (series DGS10)", "url": "https://fred.stlouisfed.org/series/DGS10"}),
  "us30y": (fred("DGS30"), 2, 0.6, {"name": "US Treasury constant-maturity yields, via FRED (series DGS30)", "url": "https://fred.stlouisfed.org/series/DGS30"}),
  "eurusd": (fred("DEXUSEU"), 4, 0.05, {"name": "Federal Reserve H.10 exchange rates, via FRED (series DEXUSEU)", "url": "https://fred.stlouisfed.org/series/DEXUSEU"}),
  "usdcop": (trm(), 2, 0.06, {"name": "Superintendencia Financiera de Colombia, TRM, via datos.gov.co", "url": "https://www.datos.gov.co/Econom-a-y-Finanzas/Tasa-de-Cambio-Representativa-del-Mercado-Historic/mcec-87by"}),
  "brent": (fred("DCOILBRENTEU"), 2, 0.25, {"name": "US Energy Information Administration, Europe Brent spot price, via FRED (series DCOILBRENTEU)", "url": "https://fred.stlouisfed.org/series/DCOILBRENTEU"}),
  "btc": (fred("CBBTCUSD"), 0, 0.35, {"name": "Coinbase, via FRED (series CBBTCUSD)", "url": "https://fred.stlouisfed.org/series/CBBTCUSD"}),
}
def yahoo(sym):
    p = os.path.join(D, f"yahoo_{sym}.json")
    if not os.path.exists(p): return []
    from datetime import datetime, timezone
    try:
        j = json.load(open(p))["chart"]["result"][0]
        rows = {}
        # Leave out today's row while the session is open: a late-started nightly run must not save a mid-day price as the close.
        reg = ((j.get("meta") or {}).get("currentTradingPeriod") or {}).get("regular") or {}
        n = len(j["timestamp"])
        if reg.get("start") and reg.get("end") and n and j["timestamp"][-1] >= reg["start"] and time.time() < reg["end"] + 30 * 60: n -= 1
        for t, c in list(zip(j["timestamp"], j["indicators"]["quote"][0]["close"]))[:n]:
            if c is not None: rows[datetime.fromtimestamp(t, timezone.utc).date().isoformat()] = float(c)
        return sorted(rows.items())
    except Exception:
        return []
# Colombian stocks: the iShares MSCI COLCAP ETF traded on the Bolsa de Valores de Colombia (no free feed of the index itself).
SRC["colcap"] = (yahoo("ICOLCAP.CL"), 0, 0.12, {"name": "iShares MSCI COLCAP ETF (ICOLCAP) on the Bolsa de Valores de Colombia, via Yahoo Finance", "url": "https://finance.yahoo.com/quote/ICOLCAP.CL/"})
OVERRIDE = {"colcap": {"name": "Colombian stocks (MSCI Colcap ETF)", "prefix": "$", "decimals": 0, "note": "Price of one unit of the iShares MSCI COLCAP ETF, in pesos. It follows the MSCI Colcap index; it is not the index level.",
                        "es": {"name": "Acciones colombianas (ETF del MSCI Colcap)", "note": "Precio de una unidad del ETF iShares MSCI COLCAP, en pesos. Sigue al índice MSCI Colcap; no es el nivel del índice."}}}
def treasury(col):
    """US Treasury daily par yield curve (the source FRED's DGS series copy), one column, oldest first."""
    rows = {}
    for p in sorted(f for f in os.listdir(D) if f.startswith("treasury_yields_") and f.endswith(".csv")):
        try:
            for r in csv.DictReader(open(os.path.join(D, p))):
                m, d_, y = r["Date"].split("/")
                if r.get(col) not in (None, "", "N/A"): rows[f"{y}-{m}-{d_}"] = float(r[col])
        except Exception:
            pass
    return sorted(rows.items())
def fill(k, extra, label, same_level):
    """Panel v10 (15 dic 2026) and Dec 19: FRED posts late or refuses downloads. The same figure from its original source
    fills only the days FRED has not posted, and only if the first new day is close to FRED's last one."""
    ser = SRC[k][0]
    if not ser or not extra: return
    add = [(d, v) for d, v in extra if d > ser[-1][0]]
    if add and same_level(add[0][1], ser[-1][1]):
        SRC[k] = (ser + add,) + SRC[k][1:3] + ({"name": SRC[k][3]["name"] + label, "url": SRC[k][3]["url"]},)
def ecb_eurusd():
    p = os.path.join(D, "ecb_eurusd.csv")
    if not os.path.exists(p): return []
    try:
        return sorted((r["TIME_PERIOD"], float(r["OBS_VALUE"])) for r in csv.DictReader(open(p)) if r.get("OBS_VALUE") not in (None, "", "NaN"))
    except Exception:
        return []
def eia_brent():
    """EIA's daily Brent spot table: one row per week ("2026 Dec-14 to Dec-18"), five weekday cells."""
    import re
    p = os.path.join(D, "eia_brent.html")
    if not os.path.exists(p): return []
    mon = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}
    out = []
    try:
        for label, rest in re.findall(r"<td class='B6'>(.*?)</td>(.*?)</tr>", open(p, encoding="latin-1").read(), re.S):
            m = re.search(r"(\d{4})\s+([A-Z][a-z]{2})-\s*(\d+)", label.replace("&nbsp;", " "))
            if not m or m.group(2) not in mon: continue
            start = date(int(m.group(1)), mon[m.group(2)], int(m.group(3)))
            for i, cell in enumerate(re.findall(r"<td class='B3'>(.*?)</td>", rest)[:5]):
                v = cell.strip().replace(",", "")
                if v: out.append(((start + timedelta(days=i)).isoformat(), float(v)))
    except Exception:
        return []
    return sorted(out)
_ecb = ecb_eurusd()
if len(_ecb) >= 5:
    SRC["eurusd"] = (_ecb, 4, 0.05, {"name": "European Central Bank, euro reference rate (2:15 p.m. Frankfurt), daily", "url": "https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/eurofxref-graph-usd.en.html"})
_pct = lambda lim: (lambda a, b: b and abs(a / b - 1) < lim)
fill("sp500", yahoo("GSPC"), "; the latest close via Yahoo Finance until FRED posts it", _pct(0.12))
fill("dow", yahoo("DJI"), "; the latest close via Yahoo Finance until FRED posts it", _pct(0.12))
fill("brent", eia_brent(), "; the latest days from the EIA's own daily table until FRED posts them", _pct(0.25))
for _k, _col in (("us2y", "2 Yr"), ("us10y", "10 Yr"), ("us30y", "30 Yr")):
    fill(_k, treasury(_col), "; the latest days from the US Treasury daily yield curve until FRED posts them", lambda a, b: abs(a - b) < 0.6)
today = date.today(); out = {"asOf": today.isoformat(), "markets": {}, "skipped": {}}
for k, (ser, dec, maxjump, src) in SRC.items():
    ser = ser[-N:]
    if len(ser) < 5: out["skipped"][k] = "too short"; continue
    if (today - date.fromisoformat(ser[-1][0])).days > 12: out["skipped"][k] = "stale"; continue
    jumps = [abs(ser[i][1] / ser[i - 1][1] - 1) for i in range(1, len(ser)) if ser[i - 1][1]]
    if k in ("us2y", "us10y", "us30y"): jumps = [abs(ser[i][1] - ser[i - 1][1]) for i in range(1, len(ser))]
    if max(jumps) > maxjump: out["skipped"][k] = "implausible jump"; continue
    out["markets"][k] = dict({"series": [[d, round(v, dec) if dec else round(v)] for d, v in ser], "source": src}, **OVERRIDE.get(k, {}))
# Fed target range: written by hand on the page; FRED's daily upper and lower limits replace it once FRED carries a newer range.
# asOf is the first day the current range was in effect (FRED dates a decision from the day after the meeting).
def fed_stat():
    up, lo = dict(fred("DFEDTARU")), dict(fred("DFEDTARL"))
    days = sorted(d for d in up if d in lo)
    if not days or (today - date.fromisoformat(days[-1])).days > 12: return None
    u, l = up[days[-1]], lo[days[-1]]
    if not (0 <= l < u <= 20 and abs(u - l - 0.25) < 1e-9): return None
    since = days[-1]
    for d in reversed(days):
        if up[d] != u or lo[d] != l: break
        since = d
    if since == days[0]: return None   # the range's start is not in the file: no honest date to show
    # Panel (16 dic): "Fed keeps raising" read as wrong next to a card that only said "in effect since". Say the previous range too.
    pd = days[days.index(since) - 1]; pu, pl = up[pd], lo[pd]
    prev = {"prevText": f"{pl:.2f}%–{pu:.2f}%", "move": "up" if pu < u else "down" if pu > u else "same"}
    sd = date.fromisoformat(since); mes = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"][sd.month - 1]
    return {"valueText": f"{l:.2f}%–{u:.2f}%", "asOf": since,
            "note": f"Range in effect since {sd.strftime('%B')} {sd.day}, {sd.year}, from the Federal Reserve's daily series.",
            "source": {"name": "Federal Reserve, federal funds target range, via FRED (series DFEDTARL and DFEDTARU)", "url": "https://fred.stlouisfed.org/series/DFEDTARU"},
            "es": {"valueText": f"{l:.2f}%–{u:.2f}%".replace(".", ","), "prevText": prev["prevText"].replace(".", ","), "note": f"Rango vigente desde el {sd.day} de {mes} de {sd.year}, según la serie diaria de la Reserva Federal."}, **prev}
MES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
def usura_stat():
    """Usury cap for consumer credit and credit cards in Colombia: 1.5 times the consumer interés bancario corriente
    that the Superintendencia Financiera certifies each month. Only a rate in force today, within plausible bounds."""
    p = os.path.join(D, "tibc.json")
    if not os.path.exists(p): return None
    try: rows = json.load(open(p))
    except Exception: return None
    for r in rows if isinstance(rows, list) else []:
        if str(r.get("modalidad", "")).strip().upper() != "CONSUMO Y ORDINARIO": continue
        try:
            d0, d1 = date.fromisoformat(r["vigencia_desde"][:10]), date.fromisoformat(r["vigencia_hasta"][:10])
            tibc = float(str(r["interes_bancario_corriente"]).replace("%", "").replace(",", ".").strip())
        except Exception: continue
        if not (d0 <= today <= d1) or not (5 <= tibc <= 60): continue
        u = round(tibc * 1.5 + 1e-9, 2); f = lambda x, sep: f"{x:.2f}".replace(".", sep)
        return {"valueText": f"{u:.2f}%", "asOf": d0.isoformat(), "until": d1.isoformat(), "tibc": tibc,
                "note": f"Highest rate a credit card or consumer loan may charge from {d0.strftime('%B')} {d0.day} to {d1.strftime('%B')} {d1.day}, {d1.year}: 1.5 times the consumer bank rate of {tibc:.2f}% certified by the Superintendencia Financiera (effective annual).",
                "source": {"name": "Superintendencia Financiera de Colombia, interés bancario corriente (resolution " + str(r.get("resolucion", "")).strip() + "), via datos.gov.co", "url": "https://www.datos.gov.co/d/pare-7x5i"},
                "es": {"valueText": f(u, ",") + "%", "note": f"Lo máximo que puede cobrar una tarjeta de crédito o un crédito de consumo del {d0.day} de {MES[d0.month - 1]} al {d1.day} de {MES[d1.month - 1]} de {d1.year}: 1,5 veces el interés bancario corriente de consumo de " + f(tibc, ",") + " % que certificó la Superintendencia Financiera (efectivo anual)."}}
    return None
def cpi_stat():
    """US inflation over 12 months from the BLS consumer price index (CPIAUCSL, seasonally adjusted) on FRED.
    Panel v10 (15 dic 2026): the page showed October's one-month change while the stories quoted November's yearly rate."""
    s = dict(fred("CPIAUCSL")); ms = sorted(s)
    if not ms: return None
    last = ms[-1]; y, m = int(last[:4]), int(last[5:7]); prev_y = f"{y - 1}-{m:02d}-01"; prev_m = f"{y if m > 1 else y - 1}-{(m - 1) or 12:02d}-01"
    if prev_y not in s or prev_m not in s or (today - date.fromisoformat(last)).days > 75: return None
    yoy = (s[last] / s[prev_y] - 1) * 100; mom = (s[last] / s[prev_m] - 1) * 100
    if not (-5 < yoy < 25 and -3 < mom < 3): return None
    MON = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
    e1 = f"{yoy:.1f}"; e2 = f"{mom:+.1f}"
    return {"month": last[:7], "yoy": round(yoy, 2), "valueText": f"{e1}% a year in {MON[m - 1]}",
            "note": f"Over the 12 months to {MON[m - 1]} {y}; {e2}% in the month (seasonally adjusted).",
            "source": {"name": "US Bureau of Labor Statistics, consumer price index (CPIAUCSL), via FRED", "url": "https://fred.stlouisfed.org/series/CPIAUCSL"},
            "es": {"valueText": e1.replace(".", ",") + f"% anual en {MES[m - 1]}", "note": f"En los 12 meses hasta {MES[m - 1]} de {y}; {e2.replace('.', ',')}% en el mes (ajustado por estacionalidad)."}}
us = usura_stat()
cs = cpi_stat()
fs = fed_stat()
out["stats"] = {}
if fs: out["stats"]["fed"] = fs
else: out["skipped"]["fed"] = "no recent FRED range"
if cs: out["stats"]["cpi"] = cs
else: out["skipped"]["cpi"] = "no recent CPI"
if us: out["stats"]["usura"] = us
else: out["skipped"]["usura"] = "no consumer rate in force today"
json.dump(out, open(os.path.join(D, "markets-live.json"), "w"), indent=1)
print("live:", sorted(out["markets"]), "skipped:", out["skipped"])
