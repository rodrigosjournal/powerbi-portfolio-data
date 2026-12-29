"""Offline tests for the Train Monitor, with a few made-up trains."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_trains as t

ST = pd.DataFrame({"code": ["ASD", "UT", "EHV"], "station": ["A", "U", "E"]})


def service(i, stops, kind="Intercity"):
    """stops: (code, arrival, delay, arrival cancelled, departure, departure cancelled)"""
    return [{"Service:RDT-ID": i, "Service:Date": "2026-11-02", "Service:Type": kind, "Stop:RDT-ID": i * 100 + k, "Stop:Station code": c,
             "Stop:Arrival time": a and f"2026-11-02T{a}:00+01:00", "Stop:Arrival delay": d, "Stop:Arrival cancelled": ac,
             "Stop:Departure time": p and f"2026-11-02T{p}:00+01:00", "Stop:Departure cancelled": pc} for k, (c, a, d, ac, p, pc) in enumerate(stops)]


def table(*s):
    return t.clean(pd.DataFrame([r for x in s for r in x]))


FULL = [("ASD", None, None, None, "07:24", False), ("UT", "07:50", 2, False, "07:53", False), ("EHV", "08:45", 6, False, None, None)]


def test_every_pair_in_travel_order():
    x = t.trips(table(service(1, FULL)), ST)
    assert set(zip(x["code"], x["code_to"], x["minute"], x["delay"])) == {("ASD", "UT", 444, 2), ("ASD", "EHV", 444, 6), ("UT", "EHV", 473, 6)}


def test_a_cancelled_part_cancels_only_the_trips_that_use_it():
    s = [("ASD", None, None, None, "07:24", False), ("UT", "07:50", 0, False, "07:53", True), ("EHV", "08:45", 0, True, None, None)]
    x = t.trips(table(service(1, s)), ST).set_index(["code", "code_to"])["cancelled"].to_dict()
    assert x == {("ASD", "UT"): 0, ("ASD", "EHV"): 1, ("UT", "EHV"): 1}


def test_buses_are_not_trains_and_strange_delays_are_left_out():
    odd = [("ASD", None, None, None, "07:24", False), ("UT", "07:50", 1450, False, None, None)]
    assert len(t.trips(table(service(1, FULL, "Snelbus ipv trein"), service(2, FULL), service(3, odd)), ST)) == 3


def test_days_count_late_and_cancelled_apart_and_only_dutch_stations():
    s = [("ASD", None, None, None, "07:24", False), ("UT", "07:50", 5, False, "07:53", False), ("EHV", "08:45", 0, True, None, None), ("MUNST", "11:00", 20, False, None, None)]
    d = t.days(table(service(1, s), service(2, FULL)), {"ASD", "UT", "EHV"}).iloc[0]
    assert (d["arrivals"], d["cancelled"], d["late3"], d["late5"], d["late15"]) == (4, 1, 2, 2, 0)


def test_numbers_never_change():
    old = pd.DataFrame({"type_no": [1, 2], "type": ["Sprinter", "Intercity"]})
    new = t.numbered(old, pd.DataFrame({"type": ["ICE", "Sprinter", "ICE"]}), ["type"], "type_no")
    assert new.set_index("type")["type_no"].to_dict() == {"Sprinter": 1, "Intercity": 2, "ICE": 3}
    assert t.numbered(pd.DataFrame(), new, ["type"], "type_no")["type_no"].tolist() == [1, 2, 3]


def test_a_new_station_loads_all_months_again(tmp_path, monkeypatch):
    monkeypatch.setattr(t, "OUT", tmp_path)
    (tmp_path / "trips_2026-09.csv.gz").write_bytes(b"")
    routes = pd.DataFrame({"from_code": ["ASD", "UT", "EHV"]})
    assert t.months_to_do(["2026-09", "2026-10"], ST, routes) == ["2026-10"]
    assert t.months_to_do(["2026-09", "2026-10"], ST, routes.head(2)) == ["2026-09", "2026-10"]
