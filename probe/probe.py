"""One-time search in the CBS catalogue: home size, type and price per m2. Side branch only."""
import json, sys
from pathlib import Path
sys.path.insert(0, "scripts")
from common import http
out = Path("probe/out"); out.mkdir(parents=True, exist_ok=True)
seen = {}
for w in ["oppervlakte", "koopwoningen", "Koopwoningen", "verkoopprij", "woningtype", "vierkante meter", "m2", "WOZ", "Voorraad woningen"]:
    try:
        r = http("GET", "https://opendata.cbs.nl/ODataCatalog/Tables", params={"$format": "json", "$filter": f"substringof('{w}',Title) or substringof('{w}',ShortDescription)", "$select": "Identifier,Title,Modified,Period"})
        for t in r.json()["value"]: seen[t["Identifier"]] = t
    except Exception as e: print("FAILED", w, str(e)[:150])
for t in sorted(seen.values(), key=lambda t: t["Modified"], reverse=True):
    if t["Modified"] >= "2024": print(t["Identifier"], "|", t["Title"], "|", t["Period"], "|", t["Modified"][:10])
for i in ["82550NED", "85791NED", "85036NED"]:
    try:
        d = http("GET", f"https://opendata.cbs.nl/ODataApi/OData/{i}/DataProperties").json()["value"]
        print("==", i, [(x["Key"], x["Title"], x.get("Unit")) for x in d])
    except Exception as e: print("FAILED", i, str(e)[:150])
