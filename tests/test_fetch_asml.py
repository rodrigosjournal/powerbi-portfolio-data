"""Offline tests for ASML Monitor, with a small copy of the summary table's layout."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_asml as fa

PAGE = """<html><body><p>Quarterly net bookings in Q4 of €13.2 billion<sup>2</sup> of which €7.4 billion is EU V</p>
<table><tr><td>(Figures in millions)</td><td>Q3 2025</td><td></td><td>Q4 2025</td><td>FY 2024</td><td>FY 2025</td></tr>
<tr><td>Total net sales</td><td>7,516</td><td></td><td>9,718</td><td>28,263</td><td>32,667</td></tr>
<tr><td>...of which Installed Base Management sales<sup>1</sup></td><td>1,962</td><td></td><td>2,134</td><td>6,494</td><td>8,193</td></tr>
<tr><td>Net bookings<sup>2</sup></td><td>5,399</td><td></td><td>13,158</td><td>18,899</td><td>3</td><td>28,035</td><td>3</td></tr>
<tr><td>Backlog<sup>4</sup></td><td></td><td></td><td></td><td>35,938</td><td>38,797</td></tr></table></body></html>"""


def test_summary_table():
    r = fa.read_release(PAGE.encode("utf-8"))
    assert r["Q4 2025"] == {"net_sales": 9718, "installed_base_sales": 2134, "net_bookings": 13158}
    assert r["FY 2025"]["backlog"] == 38797 and r["FY 2025"]["net_bookings"] == 28035
    assert "backlog" not in r["Q3 2025"]


def test_euv_orders_from_the_text():
    assert fa.euv_bookings("<p>" + PAGE.split("<p>")[1]) == 7400
    assert fa.euv_bookings("<p>Q1 net bookings of €3.6 billion of which €656 million is EUV</p>") == 656


def test_missing_quarter_is_refused():
    t = pd.DataFrame({"quarter_end": pd.to_datetime(["2025-03-31", "2025-09-30"])})
    with pytest.raises(ValueError, match="2025-06-30"):
        fa.check_quarters(t, pd.DataFrame(), pd.Timestamp("2025-11-01"))


def test_capital_spending_from_a_filing():
    xml = b"""<x xmlns="http://www.xbrl.org/2003/instance" xmlns:i="urn:i" xmlns:d="urn:d">
    <context id="a"><period><startDate>2025-01-01</startDate><endDate>2025-12-31</endDate></period></context>
    <context id="b"><segment><d:explicitMember>P</d:explicitMember></segment>
    <period><startDate>2025-01-01</startDate><endDate>2025-12-31</endDate></period></context>
    <i:Capex contextRef="a" unitRef="U_TWD">100</i:Capex><i:Capex contextRef="b" unitRef="U_TWD">7</i:Capex>
    <i:Capex contextRef="a" unitRef="U_USD">3</i:Capex></x>"""
    assert [r["val"] for r in fa.read_xbrl(xml, "Capex", "2026-04-16")] == [100]


def test_year_end_comes_from_the_filing():
    rows = [{"start": "2024-07-01", "end": "2025-06-29", "val": 5e6, "filed": "2025-08-01", "form": "10-K"}]
    facts = {"Revenues": {"units": {"USD": rows}}}
    assert fa.yearly(facts, ["Revenues"], "USD", dates=True)[2025] == pd.Timestamp("2025-06-29")
