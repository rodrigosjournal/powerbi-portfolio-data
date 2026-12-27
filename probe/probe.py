"""One-time look at the official housing sources. Lives on a side branch only."""
import json, sys
from pathlib import Path
sys.path.insert(0, "scripts")
from common import http
out = Path("probe/out"); out.mkdir(parents=True, exist_ok=True)
CBS = "https://opendata.cbs.nl/ODataApi/OData/"
def save(name, url, **params):
    try:
        r = http("GET", url, params=params or None)
        (out / name).write_bytes(r.content); print("ok", name, len(r.content))
        return r
    except Exception as e:
        print("FAILED", name, str(e)[:200])
def many(name, table, years, extra="", select=None):
    rows = []
    for y in years:
        p = {"$filter": f"Perioden eq '{y}JJ00'" + extra}
        if select: p["$select"] = select
        rows += http("GET", f"{CBS}{table}/TypedDataSet", params=p).json()["value"]
    (out / name).write_text(json.dumps(rows)); print("ok", name, len(rows))
many("prices.json", "83625NED", range(1995, 2026))
many("income.json", "86380NED", range(2011, 2026), " and KenmerkenVanHuishoudens eq '1050010'",
     "Populatie,RegioS,Perioden,ParticuliereHuishoudens_1,GemiddeldBesteedbaarInkomen_5,MediaanBesteedbaarInkomen_6")
save("index.json", CBS + "85792NED/TypedDataSet")
save("index_RegioS.json", CBS + "85792NED/RegioS")
save("gross.json", CBS + "84493NED/TypedDataSet", **{"$filter": "substringof('2025',Perioden) or substringof('2024',Perioden)"})
save("deciles.json", CBS + "83932NED/TypedDataSet", **{"$filter": "substringof('2025',Perioden)"})
for d in ["Inkomensbegrippen", "Inkomensklassen", "KenmerkenVanHuishoudens"]: save(f"dec_{d}.json", f"{CBS}83932NED/{d}")
r = save("catalog.json", "https://opendata.cbs.nl/ODataCatalog/Tables", **{"$format": "json", "$filter": "substringof('Gebieden in Nederland',Title)", "$select": "Identifier,Title,Modified"})
if r:
    for t in r.json()["value"]:
        if "2026" in t["Title"] or "2025" in t["Title"]:
            save(f"areas_{t['Title'][-4:]}.json", f"{CBS}{t['Identifier']}/TypedDataSet")
for y in (2025, 2026):
    save(f"points_{y}.json", f"https://service.pdok.nl/cbs/gebiedsindelingen/{y}/wfs/v1_0", request="GetFeature", service="WFS", version="2.0.0",
         typeName="gebiedsindelingen:gemeente_labelpoint", outputFormat="json")
