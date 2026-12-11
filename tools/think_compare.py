"""TEMPORARY experiment (11 Dec 2026, not for main): does the writer need to think before it writes?
Drafts the same recent sources with each SP_DRAFT_THINKING setting, has the editor review every draft, and prints cost
and quality side by side. Writes nothing to the drafts branch and publishes nothing. Usage: python3 tools/think_compare.py <drafts dir>"""
import json, os, sys, glob, time
sys.argv = [sys.argv[0], "/tmp/think-out"]
sys.path.insert(0, os.path.dirname(__file__))
import news_drafts as N
src_dir = os.environ.get("DRAFTS_DIR", "d")
N.SPEND["limit"] = N.SPEND["allow_today"] = 3.0          # this experiment's own ceiling: 3 dollars in all
urls = []
for f in sorted(glob.glob(os.path.join(src_dir, "2026-12-*.json")), reverse=True)[:3]:
    for a in json.load(open(f)).get("audit", []):
        u = a.get("url") or ""
        if u.startswith("http") and "bls.gov" not in u and u not in urls: urls.append(u)
urls = urls[:4]
today = N.datetime.now(N.timezone.utc).date().isoformat()
rows = []
for u in urls:
    try: src = N.text_of(N.get(u))[:9000]
    except Exception as e: print("skip", u, e); continue
    for mode in ("default", "off", "low"):
        N.DRAFT_THINKING = mode
        t0 = dict(N.TOKENS["draft"]); c0 = N.SPEND["run"]
        prompt = f"{N.SCHEMA}\n\nSource: press (evidence grade suggested: B)\nURL: {u}\nPublished: recent\nHeadline: (see source)\n\nSOURCE TEXT:\n{src}"
        row = {"url": u, "mode": mode}
        try:
            b = N.claude(prompt)
            row["draft_out_tokens"] = N.TOKENS["draft"]["out"] - t0["out"]; row["draft_usd"] = round(N.SPEND["run"] - c0, 4)
            if isinstance(b.get("source"), dict): b["source"]["url"] = u
            v = N.region_check(b, N.validate(b, today)); row["gate_ok"] = v["ok"]; row["gate_errors"] = v.get("errors", [])[:3]
            row["numbers_missing"] = N.numbers_supported(b, src)
            rv = N.review(b, src, ""); row["review_pass"] = rv.get("pass"); row["relevance"] = rv.get("relevance"); row["issues"] = rv.get("issues", [])
            row["title_en"] = b.get("title"); row["title_es"] = (b.get("es") or {}).get("title"); row["summary_es"] = (b.get("es") or {}).get("summary")
        except Exception as e: row["error"] = repr(e)[:300]
        rows.append(row); print(json.dumps(row, ensure_ascii=False)); time.sleep(1)
print("TOTAL_USD", round(N.SPEND["run"], 3), "TOKENS", json.dumps(N.TOKENS))
for mode in ("default", "off", "low"):
    r = [x for x in rows if x["mode"] == mode and "error" not in x]
    if not r: print("SUMMARY", mode, "no results"); continue
    print("SUMMARY", mode, json.dumps({"n": len(r), "avg_draft_usd": round(sum(x["draft_usd"] for x in r) / len(r), 4),
        "avg_out_tokens": round(sum(x["draft_out_tokens"] for x in r) / len(r)), "gate_ok": sum(bool(x["gate_ok"]) for x in r),
        "review_pass": sum(x.get("review_pass") is True for x in r), "avg_issues": round(sum(len(x.get("issues") or []) for x in r) / len(r), 2)}))
json.dump(rows, open("/tmp/think-compare.json", "w"), ensure_ascii=False, indent=1)
