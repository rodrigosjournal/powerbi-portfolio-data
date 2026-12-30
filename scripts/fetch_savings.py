"""Dutch Savings Monitor: prices (CBS), savings interest and deposit rate (ECB), savings amounts (DNB).
Python only collects. The joins, calculations and checks are in savings.sql."""
import csv
import io
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import duckdb
import pandas as pd

from common import ROOT, http, redact, secret, write_csv

OUT = ROOT / "data" / "savings"
CBS = "https://opendata.cbs.nl/ODataApi/odata/86141NED/TypedDataSet"
ECB = "https://data-api.ecb.europa.eu/service/data/"
DNB = "https://api.dnb.nl/statisticsdata/v2026061000/key-indicators-monetary-statistics-month"
ACCOUNTS = {  # Dutch households, average interest of all banks
    1: ("Savings account", "MIR/M.NL.B.L23.D.R.A.2250.EUR.N"),
    2: ("Fixed, up to 2 years", "MIR/M.NL.B.L22.L.R.A.2250.EUR.O"),
}


def cbs_prices(keys):
    rows = []
    for key in keys:
        dim = "Bestedingscategorieen"
        answer = http("GET", CBS, params={"$format": "json", "$filter": f"startswith({dim},'{key}')", "$select": f"{dim},Perioden,CPI_1"}).json()["value"]
        rows += [{"key": r[dim].strip(), "period": r["Perioden"], "cpi": r["CPI_1"]} for r in answer if r[dim].strip() == key]
    return pd.DataFrame(rows)


def ecb_series(key):
    text = http("GET", ECB + key + "?format=csvdata").text
    return [(r["TIME_PERIOD"], float(r["OBS_VALUE"])) for r in csv.DictReader(io.StringIO(text)) if r["OBS_VALUE"]]


def dnb_amount():
    rows, page, more = [], 1, True
    while more:
        a = http("GET", DNB, headers={"Ocp-Apim-Subscription-Key": secret("DNB_API_KEY"), "Accept": "application/json"}, params={"page": page}).json()
        rows, more, page = rows + a["records"], a["_metadata"]["hasMorePages"], page + 1
        time.sleep(2.2)  # DNB allows 30 calls per minute
    if len(rows) != a["_metadata"]["totalCount"]:
        raise ValueError(f"DNB: {len(rows)} rows, announced {a['_metadata']['totalCount']}")
    return pd.DataFrame([{"day": r["period"][:10], "eur_million": r["value"]} for r in rows
                         if r["instrument"] == "Savings" and r["instrumentSub"].startswith("Deposits redeemable at notice")])


def build(products, prices, interest, ecb, amount):
    """Runs savings.sql and returns the tables."""
    con = duckdb.connect()
    for name, df in {"raw_products": products, "raw_prices": prices, "raw_interest": interest, "raw_ecb": ecb, "raw_amount": amount}.items():
        con.register("df", df)
        days = " REPLACE (day::DATE AS day)" if "day" in df else ""
        con.execute(f"CREATE TABLE {name} AS SELECT *{days} FROM df")
        con.unregister("df")
    con.execute((ROOT / "scripts" / "savings.sql").read_text(encoding="utf-8"))
    problems = con.execute("SELECT * FROM problems LIMIT 5").fetchall()
    if problems:
        raise ValueError(f"Checks failed: {problems}")
    out = {t: con.execute(f"SELECT * FROM {t}").df() for t in ("months", "prices", "interest", "ecb")}
    if len(out["months"]) < 24:
        raise ValueError(f"Only {len(out['months'])} months")
    for df in out.values():
        df["month"] = pd.to_datetime(df["month"]).dt.strftime("%Y-%m-%d")
    out["interest"]["growth"] = out["interest"]["growth"].round(10)
    return out


def check_old(new, old):
    if old is not None and (len(new) < len(old) or new["month"].max() < old["month"].max()):
        raise ValueError(f"{len(new)} months until {new['month'].max()}, previously {len(old)} until {old['month'].max()}")


def save(tables, out):
    """Writes the tables. The date of the last update only changes when the data has changed."""
    def content():
        return {name: (out / f"{name}.csv").read_bytes() if (out / f"{name}.csv").exists() else None for name in tables}

    before = content()
    for name, df in tables.items():
        write_csv(df, out / f"{name}.csv")
    if content() == before and (out / "updated.csv").exists():
        return False
    now = datetime.now(ZoneInfo("Europe/Amsterdam")).strftime("%Y-%m-%d %H:%M")
    write_csv(pd.DataFrame([{"updated_dutch_time": now, "data_until": tables["months"]["month"].max()}]), out / "updated.csv")
    return True


def main():
    products = pd.read_csv(ROOT / "config" / "savings_products.csv")
    interest = pd.DataFrame([{"account_no": n, "period": p, "rate": v} for n, (_, key) in ACCOUNTS.items() for p, v in ecb_series(key)])
    ecb = pd.DataFrame(ecb_series("FM/D.U2.EUR.4F.KR.DFR.LEV"), columns=["day", "rate"])
    tables = build(products, cbs_prices(products["cbs_key"]), interest, ecb, dnb_amount())
    path = OUT / "months.csv"
    check_old(tables["months"], pd.read_csv(path) if path.exists() else None)
    tables["products"] = products.drop(columns="cbs_key")
    tables["accounts"] = pd.DataFrame([{"account_no": n, "account": a} for n, (a, _) in ACCOUNTS.items()])
    print("New or corrected data" if save(tables, OUT) else "Nothing new, the date stays the same")
    print("Written:", {k: len(v) for k, v in tables.items()}, "until", tables["months"]["month"].max())


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        sys.exit(f"savings FAILED: {redact(f'{type(e).__name__}: {e}')}")
