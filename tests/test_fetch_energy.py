"""Offline tests for the Energy Cost Monitor, with small answers in the shape of the API."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_energy as t


def answer(index, **series):
    return {"license": "CC BY 4.0 (creativecommons.org/licenses/by/4.0) from Bundesnetzagentur | SMARD.de",
            "series": [{"id": f"s{i}", "name": n} for i, n in enumerate(series)],
            "data": [{"timestamp": ts.isoformat(), "values": {f"s{i}": v[k] for i, v in enumerate(series.values())}} for k, ts in enumerate(index)]}


def local(start, end, freq):
    return pd.date_range(start, end, freq=freq, tz="Europe/Amsterdam", inclusive="left")


def test_price_changes_from_hours_to_quarters():
    ix = local("2025-09-30", "2025-10-01", "h").append(local("2025-10-01", "2025-10-02", "15min"))
    p = t.price_table(t.to_frame(answer(ix, Price=list(range(120)))))
    assert len(p) == 24 + 96
    assert p.groupby("date")["interval_hours"].sum().to_dict() == {"2025-09-30": 24, "2025-10-01": 24}
    assert p.iloc[23]["interval_hours"] == 1 and p.iloc[24]["interval_hours"] == .25


@pytest.mark.parametrize("day,after,hours", [("2026-03-29", "2026-03-30", 23), ("2026-10-25", "2026-10-26", 25), ("2026-12-27", "2026-12-28", 24)])
def test_days_when_the_clock_changes(day, after, hours):
    p = t.price_table(t.to_frame(answer(local(day, after, "15min"), Price=[1.0] * (hours * 4))))
    assert p["interval_hours"].sum() == hours == t.expected_hours(pd.Timestamp(day))
    assert p["timestamp_utc"].is_unique and set(p["date"]) == {day}
    assert t.find_gaps(p, pd.DataFrame(), "2026-01-01").empty


def test_gap_is_reported_and_not_filled():
    ix = local("2026-12-26", "2026-12-28", "15min")
    ix = ix[(ix < "2026-12-26 10:00+01:00") | (ix >= "2026-12-26 12:00+01:00")]
    p = t.price_table(t.to_frame(answer(ix, Price=[5.0] * len(ix))))
    g = t.find_gaps(p, pd.DataFrame(), "2026-12-27")
    assert g.to_dict("records") == [{"table": "price", "date": "2026-12-26", "hours_expected": 24, "hours_found": 22}]


@pytest.mark.parametrize("missing", [1, 3])
def test_a_few_missing_quarters_are_reported_too(missing):
    ix = local("2026-12-26", "2026-12-27", "15min").delete(range(40, 40 + missing))
    p = t.price_table(t.to_frame(answer(ix, Price=[5.0] * len(ix))))
    assert t.find_gaps(p, pd.DataFrame(), "2026-12-26")["hours_found"].tolist() == [24 - missing / 4]


def names(**extra):
    base = {n: [100.0] * 8 for n in [*t.SOURCES, *t.DEMAND]}
    base.update({"Cross border electricity trading": [1.0] * 8, "Residual load": [1.0] * 8, "Renewable share of load (%)": [50.0] * 8,
                 "Renewable share of generation (%)": [50.0] * 8})
    return {**base, **extra}


def test_production_is_mwh_per_hour_without_the_other_series():
    ix = pd.date_range("2026-12-26", periods=8, freq="15min", tz="Europe/Amsterdam")
    d = t.production_table(t.to_frame(answer(ix, **names(Solar=[0, 40, 80, 120, 10, 10, 10, None]))))
    assert list(d.columns) == ["timestamp_utc", "date", "hour", *t.SOURCES.values(), "demand"]
    assert d["sun"].iloc[0] == 60 and pd.isna(d["sun"].iloc[1])  # an incomplete hour stays empty
    assert d["gas"].tolist() == [100, 100] and d["hour"].tolist() == [0, 1]


def test_unknown_series_is_refused():
    ix = pd.date_range("2026-12-26", periods=8, freq="15min", tz="Europe/Amsterdam")
    with pytest.raises(ValueError, match="Hydro"):
        t.production_table(t.to_frame(answer(ix, **names(Hydro=[1.0] * 8))))


def test_closed_license_is_refused():
    with pytest.raises(ValueError, match="license"):
        t.check_license({"license": "private and internal use only"})


def test_merge_keeps_old_rows_and_takes_corrections():
    old = pd.DataFrame({"timestamp_utc": ["a", "b"], "v": [1, 2]})
    new = pd.DataFrame({"timestamp_utc": ["b", "c"], "v": [20, 3]})
    assert t.merge(old, new)["v"].tolist() == [1, 20, 3]


def test_chunks_cover_every_day_once():
    c = list(t.chunks(pd.Timestamp("2025-01-01"), pd.Timestamp("2025-03-10"), 1))
    assert c[0][1] == pd.Timestamp("2025-01-31") and c[-1] == (pd.Timestamp("2025-03-01"), pd.Timestamp("2025-03-10"))


def test_empty_new_value_does_not_remove_an_old_one():
    old = pd.DataFrame({"timestamp_utc": ["a"], "hour": [1], "sun": [5.0]})
    new = pd.DataFrame({"timestamp_utc": ["a", "b"], "hour": [1, 2], "sun": [None, 7.0]})
    m = t.merge(old, new)
    assert m["sun"].tolist() == [5, 7] and m["hour"].tolist() == [1, 2] and list(m.columns) == list(new.columns)


def test_missing_history_is_fetched_completely():
    today, full = pd.Timestamp("2026-12-27"), pd.DataFrame({"date": ["2019-01-01", "2026-12-28"]})
    assert t.first_day("price", pd.DataFrame(), today) == pd.Timestamp("2019-01-01")
    assert t.first_day("price", full.iloc[1:], today) == pd.Timestamp("2019-01-01")
    assert t.first_day("price", full, today) == pd.Timestamp("2026-12-20")


def test_duplicate_timestamps_are_refused():
    ix = local("2026-12-26", "2026-12-27", "h")
    with pytest.raises(ValueError, match="Duplicate"):
        t.to_frame(answer(ix.append(ix[:1]), Price=[1.0] * 25))


def test_update_time_is_kept_per_table():
    df = pd.DataFrame({"date": ["2026-12-27", "2026-12-28"]})
    a = t.note_update(pd.DataFrame(), "production", df.iloc[:1], pd.Timestamp("2026-12-27 04:17", tz="UTC"))
    b = t.note_update(a, "price", df, pd.Timestamp("2026-07-01 15:17", tz="UTC"))
    assert b["table"].tolist() == ["price", "production"] and b["data_until"].tolist() == ["2026-12-28", "2026-12-27"]
    assert b["updated_dutch_time"].tolist() == ["2026-07-01 17:17", "2026-12-27 05:17"]


def test_latest_hours_are_averages_from_today_on():
    p = pd.DataFrame({"date": ["2026-12-26", "2026-12-27", "2026-12-27", "2026-12-28"], "hour": [5, 1, 1, 0], "price_eur_mwh": [9.0, 10.0, 30.0, -5.0], "interval_hours": [.25] * 4})
    assert t.latest_hours(p, pd.Timestamp("2026-12-27")).values.tolist() == [["2026-12-27", 1, .02], ["2026-12-28", 0, -.005]]
