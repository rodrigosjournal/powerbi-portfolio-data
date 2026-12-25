"""Offline tests for Company Analyzer, with a small simulated SEC reply."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_company as fc

TODAY = pd.Timestamp("2026-12-26")


def rows(value, instant=False, last=2026):
    out = []
    for y in range(2014, last + 1):
        r = {"end": f"{y}-01-31", "val": value, "filed": f"{y}-03-15", "form": "10-K"}
        out.append(r if instant else {**r, "start": f"{y - 1}-02-01"})
    return out


def facts(last=2026):
    usd = lambda r: {"units": {"USD": r}}
    quarter = {"start": "2025-11-01", "end": "2026-01-31", "val": 999, "filed": "2026-03-15", "form": "10-K"}
    return {"Revenues": usd(rows(1000, last=last) + [quarter]), "OperatingIncomeLoss": usd(rows(50, last=last)),
            "NetIncomeLoss": usd(rows(30, last=last)), "Assets": usd(rows(400, True, last)),
            "StockholdersEquity": usd(rows(100, True, last)),
            "NetCashProvidedByUsedInOperatingActivities": usd(rows(70, last=last)),
            "PaymentsToAcquirePropertyPlantAndEquipment": usd(rows(20, last=last))}


def test_metrics_and_dupont():
    t = fc.company_table(facts()).loc[2025]
    assert t["Operating margin"] == 5 and t["Free cash flow margin"] == 5
    assert t["Net margin"] * t["Asset turnover"] * t["Leverage"] == pytest.approx(t["Return on equity"])


def test_restated_number_replaces_the_old_one():
    f = facts()
    f["NetIncomeLoss"]["units"]["USD"].append(
        {"start": "2024-02-01", "end": "2025-01-31", "val": 40, "filed": "2026-03-15", "form": "10-K"})
    assert fc.company_table(f).loc[2024, "Net margin"] == 4


def test_only_years_that_all_companies_have():
    names = ["Walmart", "Costco", "Target"]
    tables = {n: fc.company_table(facts()) for n in names}
    tables["Costco"] = fc.company_table(facts(last=2025))
    df = fc.build(tables, dict.fromkeys(names, "Retail"), TODAY)
    assert df["year"].min() == 2016 and df["year"].max() == 2024
    assert len(df) == 9 * 3 * 7
