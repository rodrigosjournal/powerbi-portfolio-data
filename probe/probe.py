"""Test only: warning events of the last 12 months for every company on a US exchange, with the text behind each code."""
import html, json, re, time, zipfile
import pandas as pd, requests
H = {"User-Agent": "powerbi-portfolio-data/1.0 (rodrigofloresayala.com; contact@rodrigofloresayala.com)"}
OUT = "probe/out"; SINCE, UNTIL = "2025-12-29", "2026-12-28"
CODES = ["1.03", "1.05", "2.04", "2.05", "2.06", "3.01", "4.01", "4.02"]
S = requests.Session(); S.headers.update(H)
tick = pd.DataFrame(S.get("https://www.sec.gov/files/company_tickers.json", timeout=60).json().values()).drop_duplicates("cik_str")
rank = {int(c): i for i, c in enumerate(tick.cik_str, 1)}; print("companies with a ticker", len(rank), flush=True)
t0 = time.time()
with S.get("https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip", stream=True, timeout=600) as r:
    print(r.status_code, r.headers.get("content-length"), flush=True)
    with open("/tmp/s.zip", "wb") as f:
        for b in r.iter_content(1 << 22): f.write(b)
print("bulk file", round(time.time() - t0), "s", flush=True)
z = zipfile.ZipFile("/tmp/s.zip"); info, rows = [], []
for c in rank:
    try: j = json.loads(z.read(f"CIK{c:010d}.json"))
    except KeyError: continue
    ex = [e for e in j["exchanges"] if e and re.search("(?i)nyse|nasdaq|cboe", e)]
    p = j["filings"]["recent"]; forms = set(p["form"])
    kind = "other" if not ex else "fund" if forms & {"N-CSR", "NPORT-P", "N-CEN"} else "empty" if j["sic"] == "6770" else "us" if forms & {"10-K", "10-Q"} else "foreign"
    n = 0
    for i, f in enumerate(p["form"]):
        if p["filingDate"][i] < SINCE: break
        if p["filingDate"][i] <= UNTIL and kind == "us" and (f == "8-K" or f.startswith("NT 10")):
            n += f == "8-K"; rows.append((c, f, p["filingDate"][i], p["items"][i], p["accessionNumber"][i], p["primaryDocument"][i]))
    info.append(dict(cik=c, rank=rank[c], tick=j["tickers"][0] if j["tickers"] else "", name=j["name"], sic=j["sic"], sicd=j["sicDescription"], ex="/".join(sorted(set(ex))), kind=kind, k8=n))
i = pd.DataFrame(info); i.to_csv(f"{OUT}/all_check.csv", index=False); print(i.kind.value_counts().to_dict(), "8-Ks", i.k8.sum(), flush=True)
pd.DataFrame(rows, columns=["cik", "form", "filed", "items", "acc", "doc"]).to_csv(f"{OUT}/all8k.csv.gz", index=False)
print("saved", len(rows))
