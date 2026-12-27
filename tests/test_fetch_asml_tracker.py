"""Offline tests for ASML Tracker, with rows and sentences as they stand in the releases."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_asml_tracker as t

NEW = ("Research and development costs (1,108.7) (1,174.4) (3,436.5) (3,635.9) Selling, general "
       "Research and development costs (1,108.7) (1,262.3) (1,184.9) (1,276.6) (1,174.4) Selling, general and administrative "
       "costs (303.2) (375.2) (302.3) (302.7) (352.6) Income from operations 2,468.4 3,431.1 3,157.8 3,456.1 5,172.8 Gain "
       "Income from operations as a percentage of net sales 32.8 % 35.3 % 36.0 % 37.1 % 44.4 % "
       "Contract liabilities 3,366.3 9,300.6 Accrued Contract liabilities 3,572.3 3,366.3 3,585.7 3,570.3 9,300.6 Accrued "
       "Net cash provided by (used in) operating activities 559.1 11,410.3 (2,185.6) 1,703.0 11,797.6 Cash flows "
       "Purchase of property, plant and equipment (295.9) (447.9) (402.4) (299.4) (413.3) Purchase")


def test_five_quarters():
    r = t.read_statements(NEW, pd.Timestamp("2026-09-30"))
    assert list(r)[0] == pd.Timestamp("2025-09-30")
    q = r[pd.Timestamp("2026-09-30")]
    assert q == {"rd": 1174.4, "sga": 352.6, "operating_profit": 5172.8, "paid_in_advance_long": 9300.6,
                 "operating_cash_flow": 11797.6, "capex": 413.3}
    assert r[pd.Timestamp("2026-03-31")]["operating_cash_flow"] == -2185.6


def test_older_layout_without_spaces():
    old = NEW.replace("activities ", "activities").replace("liabilities ", "liabilities").replace(") (", ")(")
    assert t.read_statements(old, pd.Timestamp("2026-09-30"))[pd.Timestamp("2025-12-31")]["rd"] == 1262.3


def test_missing_row_is_refused():
    with pytest.raises(ValueError, match="capex"):
        t.read_statements(NEW.replace("Purchase of property", "Buying property"), pd.Timestamp("2026-09-30"))


def test_newest_quarter():
    assert t.newest_quarter("2026-01-28") == pd.Timestamp("2025-12-31")
    assert t.newest_quarter("2026-10-14") == pd.Timestamp("2026-09-30")


def test_outlook():
    oct26 = ("Full-year 2026 total net sales expected to be between €44 billion and €45 billion, with a gross margin around 56% "
             "ASML expects Q4 2026 total net sales between €14.2 billion and €15.2 billion, and a gross margin around 57%")
    r = {x["period"]: x for x in t.read_outlook(oct26, "2026-10-14")}
    assert r["FY 2026"]["sales_low"] == 44000 and r["FY 2026"]["margin_high"] == .56
    assert r["Q4 2026"]["sales_high"] == 15200 and r["Q4 2026"]["margin_low"] == .57
    apr25 = ("2025 total net sales expected to be between €30 billion and €35 billion VELDHOVEN "
             "ASML now expects 2025 total net sales to be between €30 billion and €35 billion, with a gross margin between 51% and 53%")
    r = t.read_outlook(apr25, "2025-04-16")
    assert len(r) == 1 and r[0]["margin_low"] == .51 and r[0]["margin_high"] == .53
