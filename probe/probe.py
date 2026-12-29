"""Test only: five years of SEC insider data (Form 4). No names of people are saved."""
import io, os, time, zipfile
import pandas as pd, requests
H = {"User-Agent": "powerbi-portfolio-data/1.0 (rodrigofloresayala.com; contact@rodrigofloresayala.com)"}
OUT = "probe/out"; os.makedirs(OUT, exist_ok=True)
def get(url, quiet=False):
    time.sleep(0.15)
    r = requests.get(url, headers=H, timeout=180)
    if not quiet: print(r.status_code, len(r.content), url, flush=True)
    return r if r.ok else None
def first(paths):
    for p in paths:
        r = get(p)
        if r: return r
def tsv(z, name):
    n = next(x for x in z.namelist() if x.upper().endswith(name))
    return pd.read_csv(z.open(n), sep="\t", dtype=str, encoding="utf-8", encoding_errors="replace", quoting=3, low_memory=False)
QS = [f"{y}q{q}" for y in range(2021, 2027) for q in (1, 2, 3, 4)][3:23]
rows = []
for q in QS:
    r = first(f"https://www.sec.gov/files/{p}/data/insider-transactions-data-sets/{q}_form345.zip" for p in ("structureddata", "datastandardsinnovation"))
    z = zipfile.ZipFile(io.BytesIO(r.content))
    s, o, t = tsv(z, "SUBMISSION.TSV"), tsv(z, "REPORTINGOWNER.TSV"), tsv(z, "NONDERIV_TRANS.TSV")
    s = s[s.DOCUMENT_TYPE == "4"]
    if "AFF10B5ONE" not in s: s["AFF10B5ONE"] = None
    o = o.groupby("ACCESSION_NUMBER").agg(owner=("RPTOWNERCIK", "min"), rel=("RPTOWNER_RELATIONSHIP", lambda x: ",".join(sorted(set(",".join(x.dropna()).split(","))))), title=("RPTOWNER_TITLE", "first"))
    o = o[o.rel.str.contains("Director|Officer")]
    t = t[t.TRANS_CODE.isin(["P", "S"])].merge(s[["ACCESSION_NUMBER", "FILING_DATE", "ISSUERCIK", "ISSUERNAME", "ISSUERTRADINGSYMBOL", "AFF10B5ONE"]], on="ACCESSION_NUMBER").merge(o, on="ACCESSION_NUMBER")
    rows.append(t.assign(q=q)[["q", "ACCESSION_NUMBER", "FILING_DATE", "ISSUERCIK", "ISSUERNAME", "ISSUERTRADINGSYMBOL", "AFF10B5ONE", "owner", "rel", "title", "SECURITY_TITLE", "TRANS_DATE", "TRANS_CODE", "TRANS_SHARES", "TRANS_PRICEPERSHARE", "TRANS_ACQUIRED_DISP_CD", "SHRS_OWND_FOLWNG_TRANS", "DIRECT_INDIRECT_OWNERSHIP"]])
d = pd.concat(rows, ignore_index=True)
d["owner"] = pd.factorize(d.owner)[0]
d.to_csv(f"{OUT}/trades.csv.gz", index=False)
print("trades", len(d), "companies", d.ISSUERCIK.nunique())
# the SEC's own industry code, exchange and country of every company
info = []
for c in sorted(d.ISSUERCIK.str.zfill(10).unique()):
    r = get(f"https://data.sec.gov/submissions/CIK{c}.json", True)
    if not r: print("missing", c); continue
    j = r.json(); f = set(j["filings"]["recent"]["form"])
    info.append(dict(cik=c, name=j["name"], sic=j["sic"], sicd=j["sicDescription"], ex="/".join(sorted({x for x in j["exchanges"] if x})), tick="/".join(j["tickers"][:1]), type=j.get("entityType"), us=int(bool(f & {"10-K", "10-Q"})), foreign=int(bool(f & {"20-F", "40-F", "6-K"})), fund=int(bool(f & {"N-CSR", "NPORT-P", "N-CEN"}))))
pd.DataFrame(info).to_csv(f"{OUT}/companies.csv", index=False)
print("companies with info", len(info))
