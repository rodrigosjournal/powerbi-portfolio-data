import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
import fetch_savings as fs

MS = [str(p) for p in pd.period_range("2020-01", "2022-06", freq="M")]


def data(cut_interest=0, cpi=None):
    products = pd.DataFrame({"product_no": [0, 1], "cbs_key": ["T", "C"], "product": ["All", "Coffee"], "product_group": [None, "Food"]})
    prices = pd.DataFrame([{"key": k, "period": m.replace("-", "MM"), "cpi": 100.0 + i} for k in "TC" for i, m in enumerate(MS)]
                          + [{"key": "T", "period": "2020JJ00", "cpi": 100.0}])
    if cpi:
        prices.loc[5, "cpi"] = cpi
    interest = pd.DataFrame([{"account_no": a, "period": m, "rate": 1.2} for a in (1, 2) for m in MS[:len(MS) - cut_interest * (a == 2)]])
    ecb = pd.DataFrame([{"day": f"{m}-{d}", "rate": r} for m in MS for d, r in (("01", 2.0), ("02", 3.0))])
    amount = pd.DataFrame([{"day": f"{m}-01", "eur_million": 400000.0} for m in MS])
    return products, prices, interest, ecb, amount


def test_growth_and_monthly_average():
    t = fs.build(*data())
    g = t["interest"].query("account_no == 1").set_index("month")["growth"]
    assert g["2020-01-01"] == 1
    assert g["2021-01-01"] == pytest.approx(1.001 ** 12)
    assert t["ecb"]["ecb_rate"].unique().tolist() == [2.5]
    assert len(t["prices"]) == 2 * len(MS)


def test_only_months_that_all_sources_have():
    assert fs.build(*data(cut_interest=2))["months"]["month"].max() == "2022-04-01"


def test_a_strange_price_stops_the_job():
    with pytest.raises(ValueError, match="price jumps"):
        fs.build(*data(cpi=1000.0))


def test_older_data_never_replaces_newer():
    new, old = pd.DataFrame({"month": ["2020-01-01"]}), pd.DataFrame({"month": ["2020-01-01", "2020-02-01"]})
    with pytest.raises(ValueError, match="previously"):
        fs.check_old(new, old)


def test_date_only_changes_with_new_data(tmp_path):
    one = {"months": pd.DataFrame({"month": ["2026-09-01"]}), "prices": pd.DataFrame({"index": [100.0]})}
    assert fs.save(one, tmp_path)
    (tmp_path / "updated.csv").write_text("old")
    assert not fs.save(one, tmp_path)                       # same data: the date stays
    assert (tmp_path / "updated.csv").read_text() == "old"
    assert fs.save(one | {"prices": pd.DataFrame({"index": [100.1]})}, tmp_path)  # corrected number
    assert "2026-09-01" in (tmp_path / "updated.csv").read_text()
    (tmp_path / "updated.csv").write_text("old")
    assert fs.save(one | {"months": pd.DataFrame({"month": ["2026-09-01", "2026-10-01"]})}, tmp_path)  # new month
    assert "2026-10-01" in (tmp_path / "updated.csv").read_text()
