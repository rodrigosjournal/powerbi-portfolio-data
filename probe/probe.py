"""Test only: read the text behind each warning code of the last 12 months, to see if the code means what we think."""
import html, re, time
import pandas as pd, requests
H = {"User-Agent": "powerbi-portfolio-data/1.0 (rodrigofloresayala.com; contact@rodrigofloresayala.com)"}
OUT = "probe/out"
f = pd.read_csv(f"{OUT}/filings.csv.gz", dtype=str).drop_duplicates("acc")
f = f[f.filed >= "2025-12-29"]
CODES = ["1.03", "1.05", "2.04", "2.05", "2.06", "3.01", "4.01", "4.02", "5.01"]
rows = []
for r in f.itertuples():
    its = [i.strip() for i in str(r.items).split(",")] if r.form == "8-K" else []
    hit = [c for c in CODES if c in its]
    if not hit and not r.form.startswith("NT"): continue
    url = f"https://www.sec.gov/Archives/edgar/data/{r.cik}/{r.acc.replace('-', '')}/{r.doc}"
    time.sleep(0.15); x = requests.get(url, headers=H, timeout=60)
    t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(script|style|ix:header).*?</\1>", " ", x.text))))
    if not hit:
        m = re.search(r"(?i)part iii.{0,20}narrative", t); rows.append((r.cik, r.form, r.filed, r.form, x.status_code, url, t[m.start():m.start() + 1500] if m else t[:1500])); continue
    for c in hit:
        m = [k.start() for k in re.finditer(r"(?i)item\s*" + c.replace(".", r"\.\s*"), t)]
        rows.append((r.cik, r.form, r.filed, c, x.status_code, url, t[m[0]:m[0] + 1500] if m else ""))
d = pd.DataFrame(rows, columns=["cik", "form", "filed", "code", "status", "url", "text"])
d.to_csv(f"{OUT}/texts.csv.gz", index=False); print(d.status.value_counts().to_dict(), (d.text == "").sum(), len(d))
