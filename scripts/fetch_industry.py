"""Industry Monitor: growth by US industry, next to what GDP, interest rates and oil did.

Writes one flat file, data/industry/fact_industry.csv, with one row per quarter, industry
and indicator. If BEA fails or its data looks wrong, the old file is kept.
"""
import sys

import pandas as pd

from common import ROOT, http, redact, secret, tidy, write_csv

OUT = ROOT / "data" / "industry" / "fact_industry.csv"

# BEA's 14 private industry groups. Together they cover all private industries.
INDUSTRIES = {
    "11": "Agriculture", "21": "Mining, oil and gas", "22": "Utilities", "23": "Construction",
    "31G": "Manufacturing", "42": "Wholesale trade", "44RT": "Retail trade",
    "48TW": "Transport and storage", "51": "Information", "FIRE": "Finance and real estate",
    "PROF": "Business services", "6": "Education and health", "7": "Leisure and hospitality",
    "81": "Other services"}

# Macro Monitor series used as indicators.
INDICATORS = {"US_GDP_GROWTH": "Growth", "US_10Y": "Interest rates", "WTI_OIL": "Oil"}

QUARTERS = {"I": 1, "II": 2, "III": 3, "IV": 4, "1": 1, "2": 2, "3": 3, "4": 4}


def fetch_growth():
    """Real value added by industry, % change from the previous quarter, annualised (BEA table 9)."""
    r = http("GET", "https://apps.bea.gov/api/data", params={
        "UserID": secret("BEA_API_KEY"), "method": "GetData", "datasetname": "GDPbyIndustry",
        "TableID": "9", "Frequency": "Q", "Year": "ALL", "Industry": "ALL",
        "ResultFormat": "JSON"}).json()["BEAAPI"]
    results = r.get("Results", {})
    if isinstance(results, list):  # this BEA dataset wraps its results in a list
        results = results[0]
    if "Data" not in results:
        raise RuntimeError(f"BEA error: {results.get('Error') or r.get('Error')}")
    parts = []
    for code, name in INDUSTRIES.items():
        rows = [d for d in results["Data"] if d["Industry"] == code]
        # A quarter is stored on its last month: 2026 Q3 -> 2026-09-01
        dates = [pd.Timestamp(int(d["Year"]), QUARTERS[d["Quarter"]] * 3, 1) for d in rows]
        s = tidy(dates, [str(d["DataValue"]).replace(",", "") for d in rows])
        parts.append(pd.DataFrame({"date": s.index, "industry": name, "growth": s.values}))
    return pd.concat(parts, ignore_index=True)


def add_output_index(growth):
    """Output level with the first quarter of 2005 = 100, built from the growth rates."""
    growth = growth.sort_values(["industry", "date"])
    quarterly = (1 + growth["growth"] / 100) ** 0.25  # from annualised to one quarter
    return growth.assign(output_index=(quarterly.groupby(growth["industry"]).cumprod() * 100).round(1))


def directions(macro):
    """Did each indicator go up or down compared with the previous quarter?"""
    macro = macro.assign(date=pd.to_datetime(macro["date"]))
    parts = []
    for series_id, name in INDICATORS.items():
        s = macro[macro["series_id"] == series_id].set_index("date")["value"]
        months = 1 if series_id == "US_GDP_GROWTH" else 3  # GDP has one value per quarter
        q = s.resample("QS").agg(["mean", "count"])
        change = q["mean"].where(q["count"] == months).diff().dropna()
        change = change[change != 0]
        parts.append(pd.DataFrame({"date": change.index + pd.DateOffset(months=2), "indicator": name,
                                   "direction": ["Up" if c > 0 else "Down" for c in change]}))
    return pd.concat(parts, ignore_index=True)


def check(growth, old, today):
    counts = growth["industry"].value_counts()
    missing = set(INDUSTRIES.values()) - set(counts.index)
    if missing:
        raise ValueError(f"Missing industries: {sorted(missing)}")
    if counts.nunique() != 1 or growth.duplicated(["date", "industry"]).any():
        raise ValueError("Industries do not all have the same quarters")
    if growth["date"].min() > pd.Timestamp("2005-12-01"):
        raise ValueError(f"History starts late, at {growth['date'].min():%Y-%m}")
    if (today - growth["date"].max()).days > 250:
        raise ValueError(f"Stale, last quarter is {growth['date'].max():%Y-%m}")
    if growth["growth"].min() < -100:
        raise ValueError("Growth below -100%")
    if old is not None and growth["date"].nunique() < old["date"].nunique():
        raise ValueError("Fewer quarters than before")


def main(today=None):
    today = today or pd.Timestamp.now()
    try:
        growth = fetch_growth()
        check(growth, pd.read_csv(OUT) if OUT.exists() else None, today)
        macro = pd.read_csv(ROOT / "data" / "macro" / "fact_macro.csv")
        fact = add_output_index(growth).merge(directions(macro), on="date").sort_values(["indicator", "industry", "date"])
        if set(fact["indicator"]) != set(INDICATORS.values()):
            raise ValueError("An indicator is missing from the macro data")
        fact["date"] = fact["date"].dt.strftime("%Y-%m-%d")
        write_csv(fact, OUT)
        print(f"Industry  OK  rows={len(fact)} latest={fact['date'].max()}")
        return 0
    except Exception as e:  # keep the old file
        print(f"Industry  FAILED  {redact(e)}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
