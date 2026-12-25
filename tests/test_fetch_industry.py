"""Offline tests for Industry Monitor: BEA is replaced by a small simulated response."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_industry as fi

TODAY = pd.Timestamp("2026-12-25")


class Reply:
    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


def fake_bea(skip=()):
    roman = {1: "I", 2: "II", 3: "III", 4: "IV"}
    rows = [{"Year": str(q.year), "Quarter": roman[q.quarter], "Industry": code, "DataValue": "2.5"}
            for q in pd.period_range("2005Q2", "2026Q3", freq="Q")
            for code in [*fi.INDUSTRIES, "GDP"] if code not in skip]
    return lambda *a, **k: Reply({"BEAAPI": {"Results": [{"Data": rows}]}})


def test_writes_one_row_per_quarter_industry_and_indicator(monkeypatch, tmp_path):
    monkeypatch.setenv("BEA_API_KEY", "test")
    monkeypatch.setattr(fi, "http", fake_bea())
    monkeypatch.setattr(fi, "OUT", tmp_path / "fact_industry.csv")
    assert fi.main(TODAY) == 0
    df = pd.read_csv(fi.OUT)
    assert list(df.columns) == ["date", "industry", "growth", "output_index", "indicator", "direction"]
    assert df["industry"].nunique() == 14
    assert not df.duplicated(["date", "industry", "indicator"]).any()
    assert df["date"].min() == "2005-06-01" and df["date"].max() == "2026-09-01"


def test_old_file_is_kept_when_an_industry_is_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("BEA_API_KEY", "test")
    monkeypatch.setattr(fi, "http", fake_bea(skip=("21",)))
    monkeypatch.setattr(fi, "OUT", tmp_path / "fact_industry.csv")
    fi.OUT.write_text("date,industry\n2026-06-01,Old\n")
    assert fi.main(TODAY) == 1
    assert "Old" in fi.OUT.read_text()


def test_direction_compares_quarter_averages_and_skips_unfinished_quarters():
    oil = pd.DataFrame({"date": pd.date_range("2026-01-01", periods=8, freq="MS").strftime("%Y-%m-%d"),
                        "series_id": "WTI_OIL", "value": [60, 60, 60, 70, 80, 90, 10, 10]})
    others = pd.concat([oil.assign(series_id=s) for s in ("US_10Y", "US_GDP_GROWTH")])
    d = fi.directions(pd.concat([oil, others]))
    d = d[d["indicator"] == "Oil"]
    assert d["date"].tolist() == [pd.Timestamp("2026-06-01")] and d["direction"].tolist() == ["Up"]


def test_output_index_turns_annualised_growth_into_a_level():
    g = pd.DataFrame({"date": pd.date_range("2005-06-01", periods=4, freq="3MS"), "industry": "A", "growth": 10.0})
    index = fi.add_output_index(g)["output_index"].tolist()
    assert index[-1] == 110.0 and index == sorted(index)
