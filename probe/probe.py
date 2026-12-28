"""One-time look: neighbourhood data and regional price index. Side branch only."""
import sys
sys.path.insert(0, "scripts")
from common import http
B = "https://opendata.cbs.nl/"
def j(u, **p): return http("GET", u, params={"$format": "json", **p}).json()["value"]
for t in j(B + "ODataCatalog/Tables", **{"$filter": "substringof('wijken en buurten',Title) or substringof('postcode',Title) or substringof('buurt',Title)", "$select": "Identifier,Title,Modified"}):
    if t["Modified"] >= "2025": print(t["Identifier"], "|", t["Title"], "|", t["Modified"][:10])
for w in ("2026", "2025", "2024"):
    for t in j(B + "ODataCatalog/Tables", **{"$filter": f"substringof('Kerncijfers wijken en buurten {w}',Title)", "$select": "Identifier,Title"}):
        print("==", t)
        for x in j(f"{B}ODataApi/OData/{t['Identifier']}/DataProperties"):
            if any(k in x["Title"].lower() for k in ("woz", "opperv", "woning", "m2")): print("   ", x["Key"], "|", x["Title"], "|", x.get("Unit"))
        i = t["Identifier"]
        r = j(f"{B}ODataApi/OData/{i}/TypedDataSet", **{"$filter": "substringof('BU0363',WijkenEnBuurten)", "$top": "400"})
        k = next((k for k in r[0] if "WOZ" in k), None) if r else None
        print("   Amsterdam neighbourhoods", len(r), "with WOZ", sum(x[k] is not None for x in r) if k else None)
print("COROP", [x["Title"] for x in j(B + "ODataApi/OData/85819NED/RegioS")][:6], j(B + "ODataApi/OData/85819NED/Perioden")[-1]["Title"])
