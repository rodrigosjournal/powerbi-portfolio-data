"""Bank Monitor: Dutch banks compared, from the EBA EU-wide transparency exercise.

The banks are listed in config/banks.csv. Writes one flat file, data/bank/fact_bank.csv, with one
row per half-year, bank and metric.

The EBA stopped this series after June 2025, so the data is final: once the file exists, nothing
is downloaded again. Delete the file to rebuild it.
"""
import io
import sys

import pandas as pd

from common import ROOT, http, write_csv

OUT = ROOT / "data" / "bank" / "fact_bank.csv"
URL = "https://www.eba.europa.eu/assets/TE{}/tr_oth.csv"
FOLDERS = ["2021/Full_database", "2022/Full_database", "2023/Full_database/837203",
           "2024/Full_database/256109", "2025/Full_database/883401"]

# name: text at the start of the EBA label (capitals and brackets are ignored)
LABELS = {
    "cet1_ratio": "COMMON EQUITY TIER 1 CAPITAL RATIO TRANSITIONAL",
    "income": "TOTAL OPERATING INCOME NET",
    "admin": "ADMINISTRATIVE EXPENSES",
    "levies": "CASH CONTRIBUTIONS TO RESOLUTION FUNDS",
    "depreciation": "DEPRECIATION",
    "profit": "PROFIT OR LOSS FOR THE YEAR",
    "assets": "TOTAL ASSETS",
    "equity": "TOTAL EQUITY",
}
LOANS = "1019"  # last digits of the item code: loans at amortised cost, before impairment, per stage
YEAR_TO_DATE = ["income", "admin", "levies", "depreciation", "profit"]

# metric: (order, unit)
METRICS = {"CET1 ratio": (1, "%"), "Return on equity": (2, "%"), "Cost-to-income": (3, "%"),
           "Bad loans": (4, "%"), "Total assets": (5, "EUR bn")}

# Official figures of ING for December 2024 (EUR million and %), to prove that the right rows are read.
CONTROL = {"cet1_ratio": 0.1356, "income": 22451, "admin": 10933, "depreciation": 673, "profit": 6650,
           "assets": 1020545, "equity": 51309, "stage3": 12794, "loans": 707809}


def clean(label):
    """'(Cash contributions ...)' -> 'CASH CONTRIBUTIONS ...'"""
    text = pd.Series(label).astype(str).str.upper().str.replace(r"[^A-Z0-9 ]", " ", regex=True)
    return text.str.replace(r"\s+", " ", regex=True).str.strip()


def read_year(df, banks):
    """One row per bank and quarter, one column per figure."""
    df = df[df["LEI_Code"].isin(banks)].copy()
    df["Amount"] = pd.to_numeric(df["Amount"], errors="coerce")
    df["text"] = clean(df["Label"]).values
    df["code"] = df["Item"].astype(str).str[-4:]
    keys = ["LEI_Code", "Period"]
    out = {}
    for name, label in LABELS.items():
        rows = df[df["text"].str.startswith(label)]
        if rows.empty:
            raise ValueError(f"No label '{label}'. Labels: {sorted(df['text'].unique())}")
        rows = rows[rows["Item"] == rows["Item"].min()]  # the first line with this name is the main one
        out[name] = rows.groupby(keys)["Amount"].first()
    loans = df[(df["code"] == LOANS) & df["text"].str.contains("LOANS")]
    if loans.empty:
        raise ValueError(f"No loans per stage. Codes: {df.groupby('Item')['text'].first().to_dict()}")
    stage = pd.to_numeric(loans["ASSETS_Stages"], errors="coerce")
    out["loans"] = loans[stage.isin([1, 2, 3])].groupby(keys)["Amount"].sum()
    out["stage3"] = loans[stage == 3].groupby(keys)["Amount"].sum()
    return pd.DataFrame(out)


def last_12_months(s):
    """Results are counted from 1 January. This makes them cover the last four quarters instead."""
    year, month = s.index.get_level_values("Period") // 100, s.index.get_level_values("Period") % 100
    lei = s.index.get_level_values("LEI_Code")

    def at(period):
        return s.reindex(pd.MultiIndex.from_arrays([lei, period], names=s.index.names)).values
    rolling = s.values + at((year - 1) * 100 + 12) - at((year - 1) * 100 + month)
    return pd.Series(rolling, index=s.index).where(month != 12, s)


def bank_table(t):
    t = t.sort_index()
    y = {c: last_12_months(t[c]) for c in YEAR_TO_DATE}
    costs = y["admin"].abs() + y["depreciation"].abs() + y["levies"].abs().fillna(0)
    return pd.DataFrame({
        "CET1 ratio": t["cet1_ratio"] * 100,
        "Return on equity": y["profit"] / t["equity"] * 100,
        "Cost-to-income": costs / y["income"] * 100,
        "Bad loans": t["stage3"].fillna(0) / t["loans"] * 100,
        "Total assets": t["assets"] / 1000})


def check_control(t):
    ing = t.loc[("549300NYKK9MWM7GGW15", 202412)]
    wrong = {k: (float(ing[k]), v) for k, v in CONTROL.items() if abs(abs(ing[k]) - v) > max(abs(v) * 0.001, 0.0001)}
    if wrong:
        raise ValueError(f"ING December 2024 differs from the official figures: {wrong}")


def build(t, banks):
    df = bank_table(t).reset_index().melt(["LEI_Code", "Period"], var_name="metric").dropna()
    # Unlisted banks such as Rabobank only report in June and December. 2021-12 is the first half-year
    # with 12 months of results for every bank.
    df = df[(df["Period"] >= 202112) & (df["Period"] % 100).isin([6, 12])]
    if set(df[df["Period"] == df["Period"].max()]["LEI_Code"]) != set(banks):
        raise ValueError("A bank is missing in the last half-year")
    df["date"] = pd.to_datetime(df["Period"].astype(str), format="%Y%m").dt.strftime("%Y-%m-%d")
    df["bank"] = df["LEI_Code"].map(banks)
    df["metric_order"] = df["metric"].map(lambda m: METRICS[m][0])
    df["unit"] = df["metric"].map(lambda m: METRICS[m][1])
    df["value"] = df["value"].round(2)
    if df.duplicated(["date", "bank", "metric"]).any():
        raise ValueError("Duplicate rows")
    return df[["date", "bank", "metric", "metric_order", "unit", "value"]].sort_values(
        ["metric_order", "bank", "date"])


def main():
    if OUT.exists():
        print("Banks  OK  final data, nothing to download")
        return 0
    try:
        banks = pd.read_csv(ROOT / "config" / "banks.csv").set_index("lei")["bank"].to_dict()
        years = []
        for folder in FOLDERS:
            raw = http("GET", URL.format(folder)).content
            df = pd.read_csv(io.BytesIO(raw), encoding="utf-8", encoding_errors="replace", low_memory=False)
            years.append(read_year(df, banks))
            print(folder, len(years[-1]), "bank quarters")
        table = pd.concat(years)
        check_control(table)
        df = build(table, banks)
        write_csv(df, OUT)
        print(f"Banks  OK  rows={len(df)} latest={df['date'].max()}")
        return 0
    except Exception as e:
        print("Banks  FAILED ", type(e).__name__, str(e)[:6000])
        return 1


if __name__ == "__main__":
    sys.exit(main())
