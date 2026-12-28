"""One-time look at the train archive. Side branch only. Source: Rijden de Treinen, CC BY 4.0."""
import io, sys
from pathlib import Path
import pandas as pd, requests
H = {"User-Agent": "powerbi-portfolio-data/1.0 (rodrigofloresayala.com; contact@rodrigofloresayala.com)"}
out = Path("probe/out"); out.mkdir(parents=True, exist_ok=True)
ST = ["ASD", "ZD", "SHL", "UT", "LEDN", "GVC", "RTD", "HLM"]
trips, days = [], []
for m in ("2026-09", "2026-10", "2026-11"):
    r = requests.get(f"https://opendata.rijdendetreinen.nl/public/services/services-{m}.csv.gz", headers=H, timeout=300); r.raise_for_status()
    d = pd.read_csv(io.BytesIO(r.content), compression="gzip", low_memory=False)
    if m == "2026-09":
        print(d.dtypes); print(d.head(4).T.to_string())
        print(d["Service:Type"].value_counts().head(20)); print(d["Service:Company"].value_counts().head(12))
    print(m, len(d), d["Service:RDT-ID"].nunique(), d["Service:Date"].min(), d["Service:Date"].max())
    c = {k: k.split(":")[1].lower().replace(" ", "_") for k in d.columns}
    arr = d[d["Stop:Arrival time"].notna()]
    g = arr.assign(x=arr["Stop:Arrival cancelled"].astype(str).str.lower().eq("true"), dl=pd.to_numeric(arr["Stop:Arrival delay"], errors="coerce").fillna(0))
    days.append(g.groupby("Service:Date").agg(arrivals=("x", "size"), cancelled=("x", "sum"), late3=("dl", lambda v: (v >= 3).sum()), late5=("dl", lambda v: (v >= 5).sum())).reset_index())
    s = d[d["Stop:Station code"].isin(ST)]
    trips.append(s[["Service:RDT-ID", "Service:Date", "Service:Type", "Service:Company", "Service:Train number", "Stop:RDT-ID", "Stop:Station code", "Stop:Station name", "Stop:Arrival time", "Stop:Arrival delay", "Stop:Arrival cancelled", "Stop:Departure time", "Stop:Departure delay", "Stop:Departure cancelled"]])
t = pd.concat(trips); t.to_csv(out / "stops.csv.gz", index=False); pd.concat(days).to_csv(out / "days.csv", index=False); print("stops", len(t))
