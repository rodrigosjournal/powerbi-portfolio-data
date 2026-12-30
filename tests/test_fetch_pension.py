import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
import fetch_pension as fp


def row(fund, measure, value, period="2026-09-30T00:00:00+00:00"):
    return {"period": period, "value": value, "pensionFund": fund, "instrument": measure}


ROWS = [row("A", fp.POLICY, 120), row("A", fp.REQUIRED, 125), row("B", fp.POLICY, 130), row("B", fp.REQUIRED, 110),
        row("C", fp.POLICY, 137.5), row("C", fp.REQUIRED, 119800), row("D", fp.REQUIRED, 100),
        row("B", fp.POLICY, 90, "2026-06-30T00:00:00+00:00"), row("B", fp.REQUIRED, 110, "2026-06-30T00:00:00+00:00")]


def test_quarters_and_the_answer():
    df = fp.tidy(ROWS)
    fp.check(df)
    assert set(df["quarter"]) == {"2026Q2", "2026Q3"}
    assert fp.below_required(df).values.tolist() == [["A", 120.0, 125.0, "Below required"], ["C", 137.5, 119800.0, "Value looks wrong"]]


def test_bad_tables_are_refused():
    df = fp.tidy(ROWS)
    with pytest.raises(ValueError, match="twice"):
        fp.check(pd.concat([df, df.head(1)]))
    with pytest.raises(ValueError, match="previously"):
        fp.check(df.head(5), df)
    with pytest.raises(ValueError, match="quarter"):
        fp.tidy([row("A", fp.POLICY, 1, "2026-08-31T00:00:00+00:00")])


def test_a_missing_page_is_refused():
    with pytest.raises(ValueError, match="announced"):
        fp.get_all({"records": ROWS, "_metadata": {"page": 1, "hasMorePages": False, "totalCount": 10}})


def test_warning_before_dnb_removes_the_api_version():
    assert not fp.removal_is_near({"expectedRemovalDate": None}, date(2027, 1, 1))
    assert not fp.removal_is_near({"expectedRemovalDate": "2027-06-01T00:00:00"}, date(2027, 1, 1))
    assert fp.removal_is_near({"expectedRemovalDate": "2027-02-01T00:00:00"}, date(2027, 1, 1))
