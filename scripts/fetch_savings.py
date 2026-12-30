"""First download for the savings report: savings interest (DNB), prices (CBS) and the ECB deposit rate."""
import csv
import io
import time

import pandas as pd

from common import ROOT, http, secret, write_csv

OUT = ROOT / "data" / "savings"
DNB = "https://api.dnb.nl/statisticsdata/v2026061000/key-indicators-monetary-statistics-month"
CBS = "https://opendata.cbs.nl/ODataApi/odata/86141NED/"
ECB = "https://data-api.ecb.europa.eu/service/data/"

rows, page = [], 1
while True:
    a = http("GET", DNB, headers={"Ocp-Apim-Subscription-Key": secret("DNB_API_KEY"), "Accept": "application/json"}, params={"page": page}).json()
    rows += a["records"]
    if not a["_metadata"]["hasMorePages"]:
        break
    page += 1
    time.sleep(2.2)
assert len(rows) == a["_metadata"]["totalCount"]
write_csv(pd.DataFrame(rows), OUT / "dnb_key_indicators.csv")

props = http("GET", CBS + "DataProperties?$format=json").json()["value"]
print([(p["Key"], p["Title"], p["Type"]) for p in props])
dim = next(p["Key"] for p in props if p["Type"] == "Dimension")
cats = http("GET", CBS + dim + "?$format=json").json()["value"]
total = next(c for c in cats if "Alle bestedingen" in c["Title"])
print("CBS total:", total["Key"], total["Title"])
data = http("GET", CBS + f"TypedDataSet?$format=json&$filter={dim} eq '{total['Key']}'").json()["value"]
write_csv(pd.DataFrame(data), OUT / "cbs_cpi.csv")

for name, key in {"ecb_deposit_rate": "FM/D.U2.EUR.4F.KR.DFR.LEV", "ecb_savings_rate_notice": "MIR/M.NL.B.L23.D.R.A.2250.EUR.N",
                  "ecb_savings_rate_term": "MIR/M.NL.B.L22.L.R.A.2250.EUR.O"}.items():
    try:
        t = http("GET", ECB + key + "?format=csvdata").text
        write_csv(pd.DataFrame([{"period": r["TIME_PERIOD"], "value": r["OBS_VALUE"], "status": r.get("OBS_STATUS")} for r in csv.DictReader(io.StringIO(t))]), OUT / f"{name}.csv")
    except RuntimeError as e:
        print(name, e)
