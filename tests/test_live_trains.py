"""Offline tests for the daily train results: one made-up train per case. Times are seconds after midnight, 28 December 2026."""
import sys
from pathlib import Path

import pandas as pd
import pytest
from google.transit import gtfs_realtime_pb2

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_trains as f
import live_trains as L

DAY = "20261228"
T0 = L.midnight(DAY)
H = 3600
ST = pd.DataFrame({"stop_id": ["a1", "p", "u1", "u2", "e1"], "code": ["ASD", "ASB", "UT", "UT", "EHV"]})
STATIONS = pd.DataFrame({"code": ["ASD", "UT", "EHV"], "station": ["A", "U", "E"]})
# The train passes ASB without stopping: that is number 2 in the live file and not in the timetable
PLAN = pd.DataFrame({"trip_id": "1", "date": DAY, "type": "Intercity", "kind": "IC", "seq": [1, 3, 4], "code": ["ASD", "UT", "EHV"],
                     "arr": [10 * H, 11 * H, 12 * H], "dep": [10 * H, 11 * H + 60, 12 * H]})
PASS = ("p", 1, None, None)


def feed(seen, stops, trip="1", relation=0):
    """stops: (platform, relation, seconds late at arrival or None, seconds late at departure or None), planned as in PLAN."""
    m = gtfs_realtime_pb2.FeedMessage()
    m.header.gtfs_realtime_version, m.header.timestamp = "1.0", T0 + seen
    e = m.entity.add(id=trip)
    e.trip_update.trip.trip_id, e.trip_update.trip.start_date, e.trip_update.trip.schedule_relationship = trip, DAY, relation
    for i, (stop, rel, arr, dep) in enumerate(stops):
        u = e.trip_update.stop_time_update.add(stop_id=stop, schedule_relationship=rel)
        if arr is not None:
            u.arrival.time, u.arrival.delay = T0 + (10, 0, 11, 12)[i] * H + arr, arr
        if dep is not None:
            u.departure.time, u.departure.delay = T0 + (10, 0, 11, 12)[i] * H + (60 if i == 2 else 0) + dep, dep
    return f"{seen:06d}", m.SerializeToString()


def result(*files):
    d = L.join(PLAN, L.live_stops(L.last_seen(files)), ST)
    t = f.trips(d, STATIONS)
    return d, {(a, b): (delay, off) for a, b, delay, off in zip(t["code"], t["code_to"], t["delay"], t["cancelled"])}


def test_delay_in_whole_minutes_and_a_passed_station_is_not_a_cancellation():
    d, r = result(feed(13 * H, [("a1", 0, None, 0), PASS, ("u2", 0, 179, 120), ("e1", 0, 180, None)]))
    assert r == {("ASD", "UT"): (2, 0), ("ASD", "EHV"): (3, 0), ("UT", "EHV"): (3, 0)}  # 2:59 is under 3 minutes, 3:00 is not
    assert not d["arr_cancelled"].any()


def test_the_last_file_counts():
    early = feed(10 * H, [("a1", 0, None, 0), PASS, ("u1", 0, 0, 0), ("e1", 0, 0, None)])
    late = feed(13 * H, [("a1", 0, None, 0), PASS, ("u1", 0, 600, 600), ("e1", 0, 900, None)])
    assert result(late, early)[1][("ASD", "EHV")] == (15, 0)


def test_unknown_if_no_file_was_saved_after_the_arrival():
    d, r = result(feed(11 * H + 300, [("a1", 0, None, 0), PASS, ("u1", 0, 60, 60), ("e1", 0, 0, None)]))
    assert r == {("ASD", "UT"): (1, 0)}  # Eindhoven was still a forecast
    assert L.coverage(d, "2026-12-28", {"ASD", "UT", "EHV"}) == (2, 1)


def test_a_train_that_never_appears_is_left_out_and_counted():
    d, r = result(feed(13 * H, [("a1", 0, None, 0)], trip="other"))
    assert r == {} and L.coverage(d, "2026-12-28", {"UT", "EHV"}) == (2, 0)


def test_cancelled_train_and_cancelled_part():
    assert set(result(feed(13 * H, [("a1", 1, None, None), PASS, ("u1", 1, None, None), ("e1", 1, None, None)], relation=3))[1].values()) == {(0, 1)}
    r = result(feed(13 * H, [("a1", 1, None, None), PASS, ("u1", 0, None, 0), ("e1", 0, 60, None)]))[1]  # starts in Utrecht
    assert r == {("ASD", "UT"): (0, 1), ("ASD", "EHV"): (0, 1), ("UT", "EHV"): (1, 0)}


def test_extra_train_gets_its_planned_time_from_the_delay_and_an_extra_bus_is_left_out():
    stops = [("a1", 0, None, 0), PASS, ("u1", 0, 240, 240), ("e1", 0, 0, None)]
    d, r = result(feed(13 * H, stops, trip="2026-12-28:IFF:IC:302723", relation=1))
    x = d[d["id"].str.contains("302723")]
    assert r[("ASD", "UT")] == (4, 0) and x["type"].eq("Intercity").all() and x["arr"].tolist()[1] == "2026-12-28T11:00:00"
    assert result(feed(13 * H, stops, trip="2026-12-28:IFF:BST:909000", relation=1))[1] == {}


def test_midnight_in_summer_and_winter():
    assert pd.Timestamp(L.midnight("20261228"), unit="s") == pd.Timestamp("2026-12-27 23:00")
    assert pd.Timestamp(L.midnight("20260701"), unit="s") == pd.Timestamp("2026-06-30 22:00")


def test_best_version_is_the_one_saved_on_the_day():
    p = pd.DataFrame({"date": ["1", "1", "1", "2"], "version": ["0", "1", "2", "3"]})
    assert L.best_version(p, "1")["version"].tolist() == ["1"]
    assert L.best_version(p, "2")["version"].tolist() == ["3"]
    assert L.best_version(p, "9").empty


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(f, "OUT", tmp_path)
    pd.DataFrame({"route": [1, 2, 3], "from_code": ["ASD", "ASD", "UT"], "to_code": ["UT", "EHV", "EHV"]}).to_csv(tmp_path / "routes.csv", index=False)
    pd.DataFrame({"type_no": [7], "type": ["Intercity"]}).to_csv(tmp_path / "types.csv", index=False)
    return tmp_path


def test_a_day_is_added_once_and_a_day_with_too_little_data_is_not(out):
    good, _ = result(feed(13 * H, [("a1", 0, None, 0), PASS, ("u1", 0, 0, 0), ("e1", 0, 300, None)]))
    bad, _ = result(feed(11 * H + 300, [("a1", 0, None, 0), PASS, ("u1", 0, 60, 60), ("e1", 0, 0, None)]))
    dutch = {"ASD", "UT", "EHV"}
    assert not L.add_day("2026-12-28", bad, STATIONS, dutch) and not list(out.glob("trips_live*"))
    assert L.add_day("2026-12-28", good, STATIONS, dutch) and L.add_day("2026-12-28", good, STATIONS, dutch)
    t = pd.read_csv(out / "trips_live_2026-12.csv.gz")
    assert t.columns.tolist() == ["date", "route", "minute", "type_no", "delay", "cancelled"] and len(t) == 3
    assert t["delay"].tolist() == [0, 5, 5] and t["minute"].tolist() == [600, 600, 661]
    n = pd.read_csv(out / "days_live_2026-12.csv")
    assert n.iloc[0].tolist() == ["2026-12-28", 2, 0, 1, 1, 0]


def test_live_days_wait_for_the_archive_and_are_then_compared_and_removed(out):
    row = "date,route,minute,type_no,delay,cancelled\n"
    (out / "days_live_2026-12.csv").write_text("date,arrivals\n2026-12-28,1\n")
    pd.read_csv(pd.io.common.StringIO(row + "2026-12-28,1,600,7,2,0\n2026-12-28,1,630,7,3,0\n")).to_csv(out / "trips_live_2026-12.csv.gz", index=False)
    pd.read_csv(pd.io.common.StringIO(row + "2026-11-30,1,600,7,0,0\n")).to_csv(out / "trips_2026-11.csv.gz", index=False)
    assert f.file_list()["file"].tolist() == ["trips_2026-11.csv.gz"]
    pd.read_csv(pd.io.common.StringIO(row + "2026-12-28,1,600,7,2,0\n2026-12-28,1,630,7,2,0\n2026-12-28,1,660,7,0,1\n")).to_csv(out / "trips_2026-12.csv.gz", index=False)
    f.replace_live("2026-12")
    assert pd.read_csv(out / "live_check.csv").iloc[0].tolist() == ["2026-12-28", 3, 2, 2, 2, 1, 2]
    assert not list(out.glob("*_live_*"))
