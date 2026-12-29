"""Test only: is the SEC insider data (Forms 3, 4, 5) good enough for a report? No names of people are saved."""
import io, os, re, time, zipfile
import pandas as pd, requests
H = {"User-Agent": "powerbi-portfolio-data/1.0 (rodrigofloresayala.com; contact@rodrigofloresayala.com)"}
OUT = "probe/out"; os.makedirs(OUT, exist_ok=True)
def get(url):
    time.sleep(0.25)
    r = requests.get(url, headers=H, timeout=180)
    print(r.status_code, len(r.content), url, flush=True)
    return r if r.ok else None
def tsv(z, name):
    n = next(x for x in z.namelist() if x.upper().endswith(name))
    return pd.read_csv(z.open(n), sep="\t", dtype=str, encoding="utf-8", encoding_errors="replace", quoting=3, low_memory=False)
B = "https://www.sec.gov/files/%s/data/insider-transactions-data-sets/%s_form345.zip"
rows = []; allcodes = []
for q in ["2024q4", "2025q1", "2025q2", "2025q3", "2025q4", "2026q1", "2026q2", "2026q3"]:
    r = get(B % ("structureddata", q)) or get(B % ("datastandardsinnovation", q))
    if not r: continue
    z = zipfile.ZipFile(io.BytesIO(r.content))
    s, o, t = tsv(z, "SUBMISSION.TSV"), tsv(z, "REPORTINGOWNER.TSV"), tsv(z, "NONDERIV_TRANS.TSV")
    if q == "2026q3": print(z.namelist(), list(s), list(o), list(t), sep="\n")
    allcodes.append(t.assign(q=q).groupby(["q", "TRANS_CODE"]).size())
    o = o.groupby("ACCESSION_NUMBER").agg(owner=("RPTOWNERCIK", "min"), owners=("RPTOWNERCIK", "nunique"), rel=("RPTOWNER_RELATIONSHIP", lambda x: "/".join(sorted(set(",".join(x.dropna()).split(","))))))
    t = t[t.TRANS_CODE.isin(["P", "S"])].merge(s[["ACCESSION_NUMBER", "FILING_DATE", "DOCUMENT_TYPE", "ISSUERCIK", "ISSUERNAME", "ISSUERTRADINGSYMBOL"] + [c for c in s if c == "AFF10B5ONE"]], on="ACCESSION_NUMBER").merge(o, on="ACCESSION_NUMBER", how="left")
    rows.append(t.assign(q=q))
d = pd.concat(rows, ignore_index=True)
d["owner"] = pd.factorize(d.owner)[0]              # a number in place of the person
keep = ["q", "ACCESSION_NUMBER", "FILING_DATE", "DOCUMENT_TYPE", "ISSUERCIK", "ISSUERNAME", "ISSUERTRADINGSYMBOL", "AFF10B5ONE", "owner", "owners", "rel", "SECURITY_TITLE", "TRANS_DATE", "TRANS_CODE", "EQUITY_SWAP_INVOLVED", "TRANS_SHARES", "TRANS_PRICEPERSHARE", "TRANS_PRICEPERSHARE_FN", "TRANS_ACQUIRED_DISP_CD", "SHRS_OWND_FOLWNG_TRANS", "DIRECT_INDIRECT_OWNERSHIP"]
d[[c for c in keep if c in d]].to_csv(f"{OUT}/trades.csv.gz", index=False)
pd.concat(allcodes).to_csv(f"{OUT}/codes.csv")
print("trades", len(d))
# industry code of each company
sic = []
for q in ["2025q1", "2025q3", "2026q1", "2026q2", "2026q3"]:
    r = get(f"https://www.sec.gov/files/dera/data/financial-statement-data-sets/{q}.zip") or get(f"https://www.sec.gov/files/datastandardsinnovation/data/financial-statement-data-sets/{q}.zip") or get(f"https://www.sec.gov/files/structureddata/data/financial-statement-data-sets/{q}.zip")
    if r: sic.append(pd.read_csv(zipfile.ZipFile(io.BytesIO(r.content)).open("sub.txt"), sep="\t", dtype=str, usecols=["cik", "name", "sic"]))
if sic: pd.concat(sic).drop_duplicates("cik", keep="last").to_csv(f"{OUT}/sic.csv", index=False)
# daily: how many new forms, and can one be read the next day?
r = get("https://www.sec.gov/Archives/edgar/daily-index/2026/QTR4/index.json")
if r:
    names = sorted(i["name"] for i in r.json()["directory"]["item"] if i["name"].startswith("form.") and i["name"].endswith(".idx"))
    n = []
    for f in names[-15:]:
        x = get("https://www.sec.gov/Archives/edgar/daily-index/2026/QTR4/" + f)
        if x:
            l = [i for i in x.text.splitlines() if re.match(r"4\s", i)]
            n.append((f, len({i.split()[-1].split("/")[-1] for i in l}))); last = l
    print("form 4 per day", n)
    for i in last[:3]:
        x = get("https://www.sec.gov/Archives/" + i.split()[-1])
        if x: print(re.sub(r"<rptOwnerName>.*?</rptOwnerName>|<rptOwnerStreet.*?>.*?</rptOwnerStreet.*?>", "", x.text[x.text.find("<ownershipDocument"):])[:200])
