"""Macro Monitor: fetch official data, check it, and write CSVs for Power BI.

If a source fails, its last good rows are kept, the problem is recorded in
refresh_log.csv, and the script exits with code 1.
"""
import csv
import re
import sys
import zipfile
from io import BytesIO, StringIO, TextIOWrapper

import pandas as pd

from common import (ROOT, START, check, http, monthly_average, redact, secret, tidy, write_csv)

OUT = ROOT / "data" / "macro"
REGIONS = {"USA": "United States", "EURO": "Euro area", "WEOWORLD": "World"}


# Each function returns {source_key: Series indexed by the first day of the month}.

def fetch_bea(keys, today):
    r = http("GET", "https://apps.bea.gov/api/data", params={
        "UserID": secret("BEA_API_KEY"), "method": "GetData", "datasetname": "NIPA",
        "TableName": "T10101", "Frequency": "Q", "Year": "ALL", "ResultFormat": "JSON"}).json()["BEAAPI"]
    results = r.get("Results", {})
    if "Data" not in results:
        raise RuntimeError(f"BEA error: {results.get('Error') or r.get('Error')}")
    out = {}
    for key in keys:
        rows = [d for d in results["Data"] if d["LineNumber"] == key.split(":")[1]]
        # A quarter is stored on its last month: 2026Q3 -> 2026-09-01
        dates = [pd.Timestamp(int(d["TimePeriod"][:4]), int(d["TimePeriod"][-1]) * 3, 1) for d in rows]
        out[key] = tidy(dates, [d["DataValue"].replace(",", "") for d in rows])
    return out


def fetch_bls(keys, today):
    found = {k: [] for k in keys}
    for first in range(START.year, today.year + 1, 10):  # keyless API: 10 years per query
        r = http("POST", "https://api.bls.gov/publicAPI/v1/timeseries/data/", json={
            "seriesid": keys, "startyear": str(first),
            "endyear": str(min(first + 9, today.year))}).json()
        if r["status"] != "REQUEST_SUCCEEDED":
            raise RuntimeError(f"BLS error: {r.get('message')}")
        for s in r["Results"]["series"]:
            found[s["seriesID"]] += [(f"{d['year']}-{d['period'][1:]}-01", d["value"])
                                     for d in s["data"] if "M01" <= d["period"] <= "M12"]
    return {k: tidy(*zip(*v)) for k, v in found.items() if v}


def fetch_nyfed(keys, today):
    rows = []
    for first in range(START.year, today.year + 1, 5):
        end = min(pd.Timestamp(first + 4, 12, 31), today)
        rows += http("GET", "https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json",
                     params={"startDate": f"{first}-01-01", "endDate": f"{end:%Y-%m-%d}"}).json()["refRates"]
    rows = [r for r in rows if r.get("type") == "EFFR"]
    s = tidy([r["effectiveDate"] for r in rows], [r.get("percentRate") for r in rows])
    return {"effr": monthly_average(s, today)}


def fetch_treasury(keys, today):
    base = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv"
    frames = []
    for year in range(START.year, today.year + 1):
        text = http("GET", f"{base}/{year}/all", params={
            "type": "daily_treasury_yield_curve", "field_tdr_date_value": year, "_format": "csv"}).text
        if not text.lstrip("\ufeff").startswith("Date"):
            raise RuntimeError(f"Treasury: no CSV returned for {year}")
        frames.append(pd.read_csv(StringIO(text)))
    df = pd.concat(frames)
    dates = pd.to_datetime(df["Date"], format="%m/%d/%Y")
    return {k: monthly_average(tidy(dates, df[k]), today) for k in keys}


def fetch_eia(keys, today):
    out = {}
    for key in keys:
        rows = http("GET", "https://api.eia.gov/v2/petroleum/pri/spt/data/", params={
            "api_key": secret("EIA_API_KEY"), "frequency": "monthly", "data[0]": "value",
            "facets[series][]": key, "start": "1999-12", "sort[0][column]": "period",
            "sort[0][direction]": "asc", "length": 5000}).json()["response"]["data"]
        out[key] = tidy([r["period"] + "-01" for r in rows], [r["value"] for r in rows])
    return out


def sdmx_csv(url, params):
    df = pd.read_csv(StringIO(http("GET", url, params=params).text))
    return tidy(df["TIME_PERIOD"].astype(str), df["OBS_VALUE"])


def fetch_bis(keys, today):
    try:
        return {k: sdmx_csv(f"https://stats.bis.org/api/v2/data/dataflow/BIS/WS_EER/1.0/{k}",
                            {"startPeriod": "2000-01", "format": "csv"}) for k in keys}
    except Exception as e:
        print(f"BIS API failed ({redact(e)}); using the BIS bulk file instead")
        return bis_bulk(keys)


def bis_bulk(keys):
    """Same data from the official bulk zip: one row per series, one column per period."""
    raw = http("GET", "https://data.bis.org/static/bulk/WS_EER_csv_col.zip").content
    dims = ["FREQ", "EER_TYPE", "EER_BASKET", "REF_AREA"]
    out = {}
    with zipfile.ZipFile(BytesIO(raw)) as z:
        name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
        with z.open(name) as f:
            rows = csv.reader(TextIOWrapper(f, "utf-8-sig"))
            # Headers and cells can be plain codes ("FREQ", "M") or "CODE:Label" pairs
            header = [h.split(":")[0].strip() for h in next(rows)]
            if not set(dims) <= set(header):
                raise ValueError(f"BIS bulk file has unexpected columns: {header[:12]}")
            at = [header.index(d) for d in dims]
            months = [i for i, h in enumerate(header) if re.fullmatch(r"\d{4}-\d{2}", h)]
            for row in rows:
                key = ".".join(row[i].split(":")[0].strip() for i in at)
                if key in keys:
                    out[key] = tidy([header[i] + "-01" for i in months], [row[i] for i in months])
    return out


def fetch_ecb(keys, today):
    out = {}
    for key in keys:
        daily = "/D." in key
        s = sdmx_csv(f"https://data-api.ecb.europa.eu/service/data/{key}",
                     {"startPeriod": "1999-01-01" if daily else "2000-01", "format": "csvdata"})
        if daily:  # a policy rate holds until it changes, so fill every day before averaging
            days = pd.date_range(s.index[0], today - pd.Timedelta(days=1))
            s = monthly_average(s.reindex(days).ffill(), today)
        out[key] = s
    return out


FETCHERS = {"BEA": fetch_bea, "BLS": fetch_bls, "NYFED": fetch_nyfed, "TREASURY": fetch_treasury,
            "EIA": fetch_eia, "BIS": fetch_bis, "ECB": fetch_ecb}


def fetch_imf(old):
    """IMF growth forecasts. Older WEO editions are kept, so revisions can be shown later."""
    r = http("GET", "https://www.imf.org/external/datamapper/api/v2/NGDP_RPCH/" + "/".join(REGIONS)).json()
    source = r["indicators"]["NGDP_RPCH"]["source"]
    m = re.search(r"\((\w+) (\d{4})\)", source)
    if not m:
        raise ValueError(f"IMF: no WEO edition in '{source}'")
    edition = pd.to_datetime(f"1 {m[1]} {m[2]}", format="%d %B %Y")
    values = r["values"]["NGDP_RPCH"]
    rows = [(name, int(y), float(v), f"{edition:%Y-%m}", int(y) >= edition.year)
            for code, name in REGIONS.items() for y, v in values[code].items()
            if int(y) >= START.year and v is not None]
    new = pd.DataFrame(rows, columns=["region", "year", "gdp_growth", "edition", "is_forecast"])
    for name, g in new.groupby("region"):
        if g["year"].min() > START.year or g["year"].max() < edition.year + 1:
            raise ValueError(f"IMF: incomplete years for {name}")
    if not new["gdp_growth"].between(-20, 20).all() or new["region"].nunique() != len(REGIONS):
        raise ValueError("IMF: missing region or implausible growth rate")
    if len(old):
        new = pd.concat([old[old["edition"] != f"{edition:%Y-%m}"], new])
    new["is_latest"] = new["edition"] == new["edition"].max()
    return new.sort_values(["edition", "region", "year"])


def read_old(name, columns):
    path = OUT / name
    return pd.read_csv(path) if path.exists() else pd.DataFrame(columns=columns)


def main(today=None):
    now = pd.Timestamp.now(tz="UTC")
    today = today or now.tz_localize(None).normalize()
    cfg = pd.read_csv(ROOT / "config" / "macro_series.csv")
    old = read_old("fact_macro.csv", ["date", "series_id", "value"])
    facts, log = [], []

    def record(source, status, rows, latest, message=""):
        log.append({"source": source, "run_utc": f"{now:%Y-%m-%d %H:%M}", "status": status,
                    "rows": rows, "latest": latest, "message": message})
        print(f"{source:9} {status:7} rows={rows} latest={latest} {message}")

    for source, group in cfg.groupby("source", sort=False):
        kept = old[old["series_id"].isin(group["series_id"])]
        try:
            data = FETCHERS[source](list(group["source_key"]), today)
            parts = []
            for c in group.to_dict("records"):
                if c["source_key"] not in data:
                    raise ValueError(f"{c['series_id']}: missing from response")
                s = data[c["source_key"]]
                s = s[s.index >= START]
                check(s, c, kept[kept["series_id"] == c["series_id"]], today)
                parts.append(pd.DataFrame({"date": s.index.strftime("%Y-%m-%d"),
                                           "series_id": c["series_id"], "value": s.round(4).values}))
            part = pd.concat(parts)
            record(source, "OK", len(part), part["date"].max())
        except Exception as e:  # one broken source must not stop the others
            part = kept
            record(source, "FAILED", len(kept), kept["date"].max() if len(kept) else "", redact(e))
        if len(part):
            facts.append(part)

    old_imf = read_old("fact_forecast.csv", [])
    try:
        imf = fetch_imf(old_imf)
        record("IMF", "OK", len(imf), imf["edition"].max())
    except Exception as e:
        imf = old_imf
        record("IMF", "FAILED", len(imf), imf["edition"].max() if len(imf) else "", redact(e))

    if facts:
        write_csv(pd.concat(facts).sort_values(["series_id", "date"]), OUT / "fact_macro.csv")
    if len(imf):
        write_csv(imf, OUT / "fact_forecast.csv")
    write_csv(cfg[["series_id", "name", "region", "category", "unit", "frequency", "source",
                   "source_url", "sort_order"]], OUT / "dim_series.csv")
    write_csv(pd.read_csv(ROOT / "config" / "recessions.csv"), OUT / "recessions.csv")
    write_csv(pd.DataFrame(log), OUT / "refresh_log.csv")
    return 1 if any(x["status"] == "FAILED" for x in log) else 0


if __name__ == "__main__":
    sys.exit(main())
