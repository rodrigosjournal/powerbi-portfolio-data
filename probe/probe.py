"""One-time look: official WOZ value and average size of all homes, per municipality. Side branch only."""
import json, sys
from pathlib import Path
sys.path.insert(0, "scripts")
from common import http
out = Path("probe/out"); C = "https://opendata.cbs.nl/ODataApi/OData/"
def save(n, u, **p):
    try:
        r = http("GET", C + u, params=p or None); (out / n).write_bytes(r.content); print("ok", n, len(r.content))
    except Exception as e: print("FAILED", n, str(e)[:200])
for d in ["Eigendom", "Perioden", "TableInfos"]: save(f"woz_{d}.json", f"85036NED/{d}")
for d in ["Woningtype", "Bouwjaarklasse", "Perioden", "TableInfos"]: save(f"size_{d}.json", f"82550NED/{d}")
save("woz.json", "85036NED/TypedDataSet", **{"$filter": "Perioden eq '2026JJ00'"})
tot = json.loads((out / "size_Bouwjaarklasse.json").read_text())["value"][0]["Key"]
save("size.json", "82550NED/TypedDataSet", **{"$filter": f"Perioden eq '2026JJ00' and Bouwjaarklasse eq '{tot}'"})
for d in ["TableInfos", "DataProperties"]: save(f"k86079_{d}.json", f"86079NED/{d}")
