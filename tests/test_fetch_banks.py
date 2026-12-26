import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from fetch_banks import bank_table, half_year, half_year_before, last_12_months


def table(rows):
    df = pd.DataFrame(rows).set_index(["LEI_Code", "Period"])
    return df


def test_last_12_months_uses_the_previous_year():
    s = table([{"LEI_Code": "A", "Period": p, "v": v} for p, v in
               [(202406, 40), (202412, 100), (202506, 50)]])["v"]
    r = last_12_months(s)
    assert r[("A", 202506)] == 110  # 50 + 100 - 40
    assert r[("A", 202412)] == 100  # December is already a full year
    assert pd.isna(r[("A", 202406)])  # no previous year


def test_bank_ratios():
    t = table([{"LEI_Code": "A", "Period": 202412, "cet1_ratio": 0.15, "income": 200, "admin": -90, "levies": None,
                "depreciation": 10, "profit": 50, "assets": 9000, "equity": 500, "loans": 1000, "stage3": 20,
                "net_interest": 90},
               {"LEI_Code": "A", "Period": 202406, "assets": 11000, "net_interest": 40}])
    t["levies"] = t["levies"].astype(float)
    r = bank_table(t).loc[("A", 202412)].round(4).to_dict()
    assert r == {"CET1 ratio": 15, "Return on equity": 10, "Cost-to-income": 50, "Bad loans": 2, "Total assets": 9,
                 "Net interest margin": 1, "Net interest income": 0.05}  # 90 - 40 = 50 in the second half-year


def test_half_years():
    s = table([{"LEI_Code": "A", "Period": p, "v": v} for p, v in [(202312, 90), (202406, 40), (202412, 100)]])["v"]
    assert half_year(s)[("A", 202412)] == 60
    assert half_year(s)[("A", 202406)] == 40
    assert half_year_before(s)[("A", 202406)] == 90
    assert half_year_before(s)[("A", 202412)] == 40
