"""Download public historical series for SignalPoint's "what happened the other times" studies.
Runs on GitHub Actions (open internet). Writes raw files + a log; never fails the job."""
import json, sys, os, time, urllib.request, urllib.parse
OUT = sys.argv[1] if len(sys.argv) > 1 else "out"
os.makedirs(OUT, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (SignalPoint research; github.com/martinfgaleano-crypto/signalpoint)"}
log = {}
def get(url, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()
def save(name, url):
    try:
        b = get(url); open(os.path.join(OUT, name), "wb").write(b)
        log[name] = {"ok": True, "bytes": len(b), "url": url, "head": b[:160].decode("utf-8", "replace")}
    except Exception as e:
        log[name] = {"ok": False, "url": url, "error": repr(e)[:300]}
# Credit rates for Colombian readers (Panel 14 dic: card debt and mortgages in UVR).
# Interés bancario corriente certified monthly by the Superintendencia Financiera; the usury cap is 1.5 times the consumer rate.
save("tibc.json", "https://www.datos.gov.co/resource/pare-7x5i.json?" + urllib.parse.urlencode({"$limit": "120", "$order": "vigencia_desde DESC"}))
# UVR and IBR from Banco de la República's SDMX service. Saved raw only: the site does not show them until the format is checked
# (on Dec 14, 2026 the service answered 500 for every series, the TRM included).
for _df in ("DF_UVR", "DF_IBR"):
    save(f"banrep_{_df.lower()}.csv", f"https://totoro.banrep.gov.co/sdmx/rest/data/BANREP.CIE,{_df}?format=csvfile&lastNObservations=30")
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id="
# Since Dec 19, 2026 FRED answers 403 to part of a fast burst of requests (4 of 16 went through on Dec 21).
# Ask one series at a time with a pause, and try a refused one again later, calmly.
for sid in ["DFEDTARU", "DFEDTARL", "DFEDTAR", "SP500", "NASDAQCOM", "DJIA", "DCOILBRENTEU", "DEXUSEU", "DEXUSAL", "DGS10", "DGS2", "DGS30", "DTB3", "CBBTCUSD", "CPIAUCSL"]:
    for wait in (0, 20, 60):
        time.sleep(wait)
        save(f"fred_{sid}.csv", FRED + sid)
        if log[f"fred_{sid}.csv"]["ok"]: break
    time.sleep(3)
# Euro: the European Central Bank's daily reference rate, the source the site names on the euro card (FRED's DEXUSEU is the
# Federal Reserve's weekly H.10, published once a week). Brent: the EIA's own daily table, the source FRED copies.
save("ecb_eurusd.csv", "https://data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A?format=csvdata&lastNObservations=40")
save("eia_brent.html", "https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=RBRTE&f=D")
# US Treasury daily par yield curve, the official source behind FRED's DGS series: fills the days FRED has not delivered.
_y = time.gmtime().tm_year
for _yr in (_y - 1, _y):
    save(f"treasury_yields_{_yr}.csv", f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{_yr}/all?type=daily_treasury_yield_curve&field_tdr_date_value={_yr}&page&_format=csv")
# TRM (Superfinanciera via datos.gov.co, Socrata)
save("trm.csv", "https://www.datos.gov.co/resource/32sa-8pi3.csv?$limit=20000&$order=vigenciadesde")
if not log["trm.csv"]["ok"]:
    time.sleep(5); save("trm.csv", "https://www.datos.gov.co/api/views/32sa-8pi3/rows.csv?accessType=DOWNLOAD")
# Banco de la República pages that link to the policy-rate series (to discover the export URLs)
save("banrep_tpm_page.html", "https://www.banrep.gov.co/es/estadisticas/tasas-de-interes-de-politica-monetaria")
save("banrep_node50426.html", "https://www.banrep.gov.co/es/node/50426")
save("uba_tasas.html", "https://uba.banrep.gov.co/htmlcommons/SeriesHistoricas/tasas-interes.html")
# Yahoo daily history (long range)
now = int(time.time())
for sym in ["^GSPC", "^DJI", "COP=X", "COLO", "EC", "CIB", "BZ=F", "^TNX", "ICOLCAP.CL"]:
    q = urllib.parse.quote(sym)
    save(f"yahoo_{sym.replace('^','').replace('=','_')}.json", f"https://query2.finance.yahoo.com/v8/finance/chart/{q}?period1=946684800&period2={now}&interval=1d")
    time.sleep(1)
# Central bank policy rates (BIS), daily: Colombia and US
save("bis_cbpol_CO.csv", "https://stats.bis.org/api/v2/data/dataflow/BIS/WS_CBPOL/1.0/D.CO?format=csv")
if not log["bis_cbpol_CO.csv"]["ok"]:
    save("bis_cbpol_CO.csv", "https://stats.bis.org/api/v1/data/WS_CBPOL/D.CO/all?format=csv")
save("fred_COLCPIALLMINMEI.csv", FRED + "COLCPIALLMINMEI")
# Probe candidate sources for the MSCI Colcap (Bolsa de Valores de Colombia); results go to colcap_probe.json
probe = {}
for name, url in [
    ("yahoo_ICOLCAP.CL", f"https://query2.finance.yahoo.com/v8/finance/chart/ICOLCAP.CL?range=1mo&interval=1d"),
    ("yahoo_COLCAP.CL", f"https://query2.finance.yahoo.com/v8/finance/chart/COLCAP.CL?range=1mo&interval=1d"),
    ("yahoo_^MXCO", f"https://query2.finance.yahoo.com/v8/finance/chart/%5EMXCO?range=1mo&interval=1d"),
    ("stooq_colcap", "https://stooq.com/q/d/l/?s=%5Ecolcap&i=d"),
    ("bvc_rest", "https://rest.bvc.com.co/market-information/rv/lvl-2/index/history?filters[marketDataRv][indexCode]=COLCAP"),
    ("bvc_site", "https://www.bvc.com.co/indices/colcap"),
    ("investing", "https://www.investing.com/indices/colcap-historical-data"),
    ("wsj", "https://www.wsj.com/market-data/quotes/index/CO/XBOG/COLCAP/historical-prices"),
]:
    try:
        b = get(url, timeout=30); probe[name] = {"ok": True, "bytes": len(b), "head": b[:400].decode("utf-8", "replace")}
    except Exception as e:
        probe[name] = {"ok": False, "error": repr(e)[:200]}
json.dump(probe, open(os.path.join(OUT, "colcap_probe.json"), "w"), indent=1, ensure_ascii=False)
# Look for Banco de la República policy-rate datasets on datos.gov.co
save("catalog_banrep.json", "https://api.us.socrata.com/api/catalog/v1?domains=www.datos.gov.co&q=" + urllib.parse.quote("tasa de intervención política monetaria") + "&limit=20")
save("catalog_ipc.json", "https://api.us.socrata.com/api/catalog/v1?domains=www.datos.gov.co&q=" + urllib.parse.quote("IPC variación mensual") + "&limit=20")
# FOMC meeting calendars (Federal Reserve): current page + yearly historical pages
os.makedirs(os.path.join(OUT, "fomc"), exist_ok=True)
save("fomc/current.html", "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm")
for y in range(2000, 2021):
    save(f"fomc/{y}.html", f"https://www.federalreserve.gov/monetarypolicy/fomchistorical{y}.htm"); time.sleep(0.5)
json.dump(log, open(os.path.join(OUT, "log.json"), "w"), indent=1, ensure_ascii=False)
print(json.dumps({k: v.get("ok") for k, v in log.items()}))
