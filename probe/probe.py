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
    except Exception as e:
        print("FAILED", name, str(e)[:200])
for y, n in [("2027", "stcrt-2026-38415"), ("2026", "stcrt-2025-36471")]:
    save(f"norms_{y}.html", f"https://zoek.officielebekendmakingen.nl/{n}.html")
    save(f"norms_{y}.xml", f"https://zoek.officielebekendmakingen.nl/{n}.xml")
save("wetten.html", "https://wetten.overheid.nl/BWBR0032503")
for t in ["83625NED", "86380NED", "85792NED", "83932NED", "84493NED"]:
    for part in ["TableInfos", "DataProperties"]:
        save(f"{t}_{part}.json", f"{CBS}{t}/{part}")
save("83625NED_data.json", CBS + "83625NED/TypedDataSet")
save("83625NED_RegioS.json", CBS + "83625NED/RegioS")
for d in ["RegioS", "Perioden", "KenmerkenVanHuishoudens", "Populatie"]:
    save(f"86380NED_{d}.json", f"{CBS}86380NED/{d}")
for k in "AOP":
    save(f"ecb_{k}.csv", f"https://data-api.ecb.europa.eu/service/data/MIR/M.NL.B.A2C.{k}.R.A.2250.EUR.N", format="csvdata")
