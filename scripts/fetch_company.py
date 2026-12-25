"""Company Analyzer: annual results of 25 US companies, from the SEC (10-K reports).

The companies are listed in config/companies.csv.

Writes one flat file, data/company/fact_company.csv, with one row per year, company and
metric. If the SEC fails or its data looks wrong, the old file is kept.
"""
import sys
import time

import pandas as pd

from common import ROOT, http, write_csv

OUT = ROOT / "data" / "company" / "fact_company.csv"
FIRST_YEAR = 2016

# Companies can use different names for the same line, and change them over time.
TAGS = {
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet",
                "SalesRevenueGoodsNet"],
    "operating_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic"],
    "assets": ["Assets"],
    "equity": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "operating_cash": ["NetCashProvidedByUsedInOperatingActivities",
                       "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
}

# metric: (order, unit)
METRICS = {"Revenue growth": (1, "%"), "Operating margin": (2, "%"), "Return on equity": (3, "%"),
           "Free cash flow margin": (4, "%"), "Net margin": (5, "%"), "Asset turnover": (6, "x"),
           "Leverage": (7, "x")}

# Nvidia reported capital spending under a name of its own until 2020, which the SEC data leaves out.
KNOWN_GAPS = [("Nvidia", "Free cash flow margin")]


def fiscal_year(end):
    """A year that ends in January 2026 is mostly 2025, so it is called 2025."""
    return end.year if end.month >= 6 else end.year - 1


def annual(facts, tags):
    """Series per fiscal year from 10-K reports. The latest filing wins, so restatements are used."""
    parts = []
    for tag in tags:
        rows = facts.get(tag, {}).get("units", {}).get("USD", [])
        rows = [r for r in rows if r["form"] in ("10-K", "10-K/A")]
        df = pd.DataFrame(rows, columns=["start", "end", "val", "filed"])
        df["end"] = pd.to_datetime(df["end"])
        if df["start"].notna().any():  # results cover a period: keep full years only
            days = (df["end"] - pd.to_datetime(df["start"])).dt.days
            df = df[days.between(350, 380)]
        df = df.sort_values("filed").drop_duplicates("end", keep="last")
        parts.append(df.set_index("end")["val"])
    table = pd.concat(parts, axis=1)
    if tags is TAGS["revenue"]:
        return table.max(axis=1).dropna()  # total revenue is the largest revenue line
    return table.bfill(axis=1).iloc[:, 0].dropna()  # otherwise the first name that has a value


def company_table(facts):
    revenue = annual(facts, TAGS["revenue"])
    t = pd.DataFrame({k: annual(facts, v) for k, v in TAGS.items()}).reindex(revenue.index).astype(float)
    t.index = [fiscal_year(d) for d in t.index]
    t = t[~t.index.duplicated(keep="last")].sort_index()
    cash = t["operating_cash"] - t["capex"]
    return pd.DataFrame({
        "Revenue growth": (t["revenue"] / t["revenue"].shift() - 1) * 100,
        "Operating margin": t["operating_income"] / t["revenue"] * 100,
        "Return on equity": t["net_income"] / t["equity"] * 100,
        "Free cash flow margin": cash / t["revenue"] * 100,
        "Net margin": t["net_income"] / t["revenue"] * 100,
        "Asset turnover": t["revenue"] / t["assets"],
        "Leverage": t["assets"] / t["equity"]})


def build(tables, industries, today):
    parts = [t.rename_axis("year").reset_index().melt("year", var_name="metric").assign(company=name)
             for name, t in tables.items()]
    df = pd.concat(parts, ignore_index=True).query("year >= @FIRST_YEAR")
    known = pd.Series(list(zip(df["company"], df["metric"])), index=df.index).isin(KNOWN_GAPS) & df["value"].isna()
    # Only years that every company has reported, so the comparison is fair.
    complete = df[df["value"].notna() | known].groupby("year").size() == len(industries) * len(METRICS)
    years = complete[complete].index
    missing = set(range(FIRST_YEAR, max(years, default=0) + 1)) - set(years)
    if missing or not len(years):
        gaps = df[df["value"].isna() & ~known].groupby(["company", "metric"])["year"].agg(["min", "max"])
        raise ValueError(f"Incomplete years {sorted(missing)}: {sorted(gaps.to_records().tolist())}")
    if max(years) < today.year - 2:
        raise ValueError(f"Stale, last complete year is {max(years)}")
    df = df[df["year"].isin(years)].dropna()
    if not df[df["metric"].str.contains("margin|growth")]["value"].between(-100, 200).all():
        raise ValueError("A margin or growth rate is outside -100% to 200%")
    if (df[df["metric"] == "Leverage"]["value"] <= 0).any():
        raise ValueError("A company has negative equity, so return on equity has no meaning")
    df["industry"] = df["company"].map(industries)
    df["metric_order"] = df["metric"].map(lambda m: METRICS[m][0])
    df["unit"] = df["metric"].map(lambda m: METRICS[m][1])
    df["value"] = df["value"].round(2)
    return df[["year", "industry", "company", "metric", "metric_order", "unit", "value"]].sort_values(
        ["metric_order", "industry", "company", "year"])


def main(today=None):
    today = today or pd.Timestamp.now()
    try:
        companies = pd.read_csv(ROOT / "config" / "companies.csv")
        tables = {}
        for name, cik in zip(companies["company"], companies["cik"]):
            r = http("GET", f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json").json()
            tables[name] = company_table(r["facts"]["us-gaap"])
            time.sleep(0.5)  # the SEC allows 10 requests per second
        df = build(tables, dict(zip(companies["company"], companies["industry"])), today)
        if OUT.exists() and df["year"].nunique() < pd.read_csv(OUT)["year"].nunique():
            raise ValueError("Fewer years than before")
        write_csv(df, OUT)
        print(f"Company  OK  rows={len(df)} latest={df['year'].max()}")
        return 0
    except Exception as e:  # keep the old file
        print("Company  FAILED ", type(e).__name__, str(e)[:3000])
        return 1


if __name__ == "__main__":
    sys.exit(main())
