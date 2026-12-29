"""Test only: 8-K event codes and main results of the 1,000 largest US-listed companies."""
import os, time
import pandas as pd, requests
H = {"User-Agent": "powerbi-portfolio-data/1.0 (rodrigofloresayala.com; contact@rodrigofloresayala.com)"}
OUT = "probe/out"; os.makedirs(OUT, exist_ok=True)
def get(url, quiet=True):
    time.sleep(0.13)
    r = requests.get(url, headers=H, timeout=120)
    if not quiet or not r.ok: print(r.status_code, len(r.content), url, flush=True)
    return r.json() if r.ok else None
t = pd.DataFrame(get("https://www.sec.gov/files/company_tickers.json", False).values()).drop_duplicates("cik_str")   # largest first
rows, info = [], []
KEEP = ("8-K", "8-K/A", "NT 10-K", "NT 10-Q", "10-K", "10-Q", "10-K/A", "10-Q/A", "20-F", "40-F")
for rank, (c, tick) in enumerate(zip(t.cik_str, t.ticker), 1):
    if len(info) >= 1000: break
    j = get(f"https://data.sec.gov/submissions/CIK{c:010d}.json")
    if not j: continue
    parts = [j["filings"]["recent"]]
    if not {"10-K", "10-Q"} & set(parts[0]["form"]) or not any(j["exchanges"]): continue
    if min(parts[0]["filingDate"]) > "2021-10-01":
        parts += [p for p in (get("https://data.sec.gov/submissions/" + f["name"]) for f in j["filings"]["files"] if f["filingTo"] >= "2021-10-01") if p]
    info.append(dict(cik=c, rank=rank, tick=tick, name=j["name"], sic=j["sic"], sicd=j["sicDescription"]))
    for p in parts:
        for i, f in enumerate(p["form"]):
            if f in KEEP and p["filingDate"][i] >= "2021-10-01":
                rows.append((c, f, p["filingDate"][i], p["acceptanceDateTime"][i], p["reportDate"][i], p["items"][i], p["accessionNumber"][i], p["primaryDocument"][i]))
pd.DataFrame(info).to_csv(f"{OUT}/big.csv", index=False)
pd.DataFrame(rows, columns=["cik", "form", "filed", "accepted", "period", "items", "acc", "doc"]).to_csv(f"{OUT}/filings.csv.gz", index=False)
print("companies", len(info), "filings", len(rows))
fr = []
for tag in ["NetIncomeLoss", "NetCashProvidedByUsedInOperatingActivities", "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "OperatingIncomeLoss"]:
    for y in (2023, 2024, 2025):
        j = get(f"https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/CY{y}.json", False)
        if j: fr += [(tag, y, d["cik"], d["start"], d["end"], d["val"]) for d in j["data"]]
pd.DataFrame(fr, columns=["tag", "year", "cik", "start", "end", "val"]).to_csv(f"{OUT}/results.csv.gz", index=False)
