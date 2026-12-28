"""Train Monitor: yesterday's trains, from the live files that collect_trains.py saves every 20 minutes.

  trips_live_YYYY-MM.csv.gz, days_live_YYYY-MM.csv   same columns as the archive files, one day added every morning
  live_days.csv                                      per day: planned arrivals, arrivals with a known result, and if the day is used

The live file (OVapi, GTFS-Realtime) has the times; the timetable file (OVapi, GTFS) says which stops were planned and the type of train.
Nothing is estimated. The result of an arrival is known only if a live file was saved after its planned and its real time; the rest is
left out, and so is a whole day with less than 95% known. When the archive publishes the month, it replaces these files.
"""
import gzip
import io
import os
import sys
import zipfile

import pandas as pd
from google.transit import gtfs_realtime_pb2

import fetch_trains as f
from common import ROOT, http, write_csv

TIMETABLE = "http://gtfs.ovapi.nl/nl/gtfs-nl.zip"
RAW = ROOT / "raw" / "timetable"
ENOUGH = 0.95
SKIPPED, CANCELED = 1, 3  # GTFS-Realtime codes: a stop is skipped, a trip is cancelled


def midnight(day):
    """Seconds since 1970 at the start of the timetable day: noon minus 12 hours, as GTFS defines it."""
    return int((pd.Timestamp(f"{day} 12:00", tz=f.ZONE) - pd.Timedelta(hours=12)).timestamp())


def seconds(s):
    p = s.str.split(":", expand=True).astype(int)
    return p[0] * 3600 + p[1] * 60 + p[2]


# ---------- timetable ----------
def timetable(z, dates):
    """Planned stops of all trains on these dates (YYYYMMDD), and the station of each platform."""
    rd = lambda n, cols: pd.read_csv(z.open(n), dtype=str, usecols=cols)
    routes = rd("routes.txt", ["route_id", "route_type"]).query("route_type == '2'")
    t = rd("trips.txt", ["route_id", "service_id", "trip_id", "realtime_trip_id", "trip_long_name"])
    t = t[t["route_id"].isin(routes["route_id"]) & t["realtime_trip_id"].str.startswith("IFF:", na=False)]  # IFF: the national rail timetable
    d = rd("calendar_dates.txt", ["service_id", "date", "exception_type"])
    t = t.merge(d[d["date"].isin(dates) & d["exception_type"].eq("1")][["service_id", "date"]], on="service_id")
    st = rd("stops.txt", ["stop_id", "zone_id"])
    st = st[st["zone_id"].str.startswith("IFF:", na=False)]
    st = pd.DataFrame({"stop_id": st["stop_id"], "code": st["zone_id"].str[4:].str.upper()})
    ids, keep = set(t["trip_id"]), []
    cols = ["trip_id", "stop_sequence", "stop_id", "arrival_time", "departure_time"]
    for c in pd.read_csv(z.open("stop_times.txt"), dtype=str, usecols=cols, chunksize=2_000_000):
        keep.append(c[c["trip_id"].isin(ids)])
    s = pd.concat(keep).merge(st, on="stop_id")
    s = pd.DataFrame({"trip_id": s["trip_id"], "seq": s["stop_sequence"].astype(int), "code": s["code"], "arr": seconds(s["arrival_time"]), "dep": seconds(s["departure_time"])})
    t = t.assign(kind=t["realtime_trip_id"].str.split(":").str[1]).rename(columns={"trip_long_name": "type"})
    return t[["trip_id", "date", "type", "kind"]].merge(s, on="trip_id").sort_values(["date", "trip_id", "seq"]), st


# ---------- live files ----------
def last_seen(files):
    """Each train as it was in the last live file that contains it. files: (name, bytes), any order."""
    seen = {}
    for _, data in sorted(files):
        m = gtfs_realtime_pb2.FeedMessage()
        m.ParseFromString(data)
        for e in m.entity:
            u = e.trip_update
            seen[(u.trip.trip_id, u.trip.start_date)] = (m.header.timestamp, u)
    return seen


def live_stops(seen):
    rows = []
    for (trip, date), (ts, u) in seen.items():
        off = u.trip.schedule_relationship == CANCELED
        for i, x in enumerate(u.stop_time_update, 1):
            a, d = x.HasField("arrival"), x.HasField("departure")
            rows.append((trip, date, ts, i, x.stop_id, off or x.schedule_relationship == SKIPPED,
                         x.arrival.time if a else None, x.arrival.delay if a else None,
                         x.departure.time if d else None, x.departure.delay if d else None))
    times = {c: float for c in ("real_arr", "arr_late", "real_dep", "dep_late")}
    return pd.DataFrame(rows, columns=["trip_id", "date", "seen", "seq", "stop_id", "off", *times]).astype(times)


def join(plan, live, st):
    """One row per planned stop, in the columns of the archive. Unknown results have no arrival delay."""
    base = {d: midnight(d) for d in set(plan["date"]) | set(live["date"])}
    ends = plan.groupby(["date", "trip_id"])["seq"]
    p = plan.assign(first=ends.transform("min").eq(plan["seq"]), last=ends.transform("max").eq(plan["seq"]))
    p = p.merge(live, on=["trip_id", "date", "seq"], how="left")
    start = p["date"].map(base)
    p["plan_arr"], p["plan_dep"] = (start + p["arr"]).where(~p["first"]), (start + p["dep"]).where(~p["last"])
    p["late"] = p["real_arr"] - p["plan_arr"]

    # Extra trains are only in the live file: the planned time is the real time minus the delay
    x = live[~pd.MultiIndex.from_frame(live[["trip_id", "date"]]).isin(pd.MultiIndex.from_frame(plan[["trip_id", "date"]]))]
    x = x[x["real_arr"].notna() | x["real_dep"].notna()].merge(st, on="stop_id")
    x["type"] = x["trip_id"].str.split(":").str[2].map(plan.drop_duplicates("kind").set_index("kind")["type"])  # 2026-12-28:IFF:IC:302723
    x = x[x["type"].notna()].assign(plan_arr=x["real_arr"] - x["arr_late"], plan_dep=x["real_dep"] - x["dep_late"], late=x["arr_late"])

    d = pd.concat([p, x], ignore_index=True)
    off = d["off"].eq(True)
    here = d["real_arr"].notna() | d["real_dep"].notna()
    d["arr_cancelled"] = off | (here & d["plan_arr"].notna() & d["real_arr"].isna())  # it only departs here: the part before was cancelled
    d["dep_cancelled"] = off | (here & d["plan_dep"].notna() & d["real_dep"].isna())
    known = d["seen"].ge(d["plan_arr"]) & (d["arr_cancelled"] | d["seen"].ge(d["real_arr"]))
    d["arr_delay"] = (d["late"].clip(lower=0) // 60).where(~d["arr_cancelled"], 0).where(known)
    clock = lambda s: pd.to_datetime(s, unit="s", utc=True).dt.tz_convert(f.ZONE).dt.strftime("%Y-%m-%dT%H:%M:%S")
    d["arr"], d["dep"], d["id"], d["stop"] = clock(d["plan_arr"]), clock(d["plan_dep"]), d["date"] + ":" + d["trip_id"], d["seq"]
    d = d[~d["type"].str.contains("bus|metro|taxi", case=False)]
    return d[["id", "type", "stop", "code", "arr", "arr_delay", "arr_cancelled", "dep", "dep_cancelled"]]


def best_version(plans, date):
    """The timetable as it was saved on the day itself, or else the first one after it."""
    p = plans[plans["date"].eq(date)]
    versions = sorted(set(p["version"]))
    return p[p["version"].eq(max([v for v in versions if v <= date], default=versions[0] if versions else ""))]


def coverage(d, day, dutch):
    a = d[d["arr"].str[:10].eq(day) & d["code"].isin(dutch)]
    return len(a), int(a["arr_delay"].notna().sum())


# ---------- files ----------
def put(name, new, day):
    """Add or replace one day in a file."""
    old = f.read(name)
    if len(old):
        new = pd.concat([old[old["date"].ne(day)], new], ignore_index=True)
    return new.sort_values([c for c in ("date", "route", "minute") if c in new], kind="stable")


def add_day(day, d, stations, dutch):
    planned, known = coverage(d, day, dutch)
    used = planned > 0 and known / planned >= ENOUGH
    print(f"{day}: {planned} planned arrivals, {known} known ({known / max(planned, 1):.1%}), used: {used}")
    write_csv(put("live_days.csv", pd.DataFrame([{"date": day, "planned": planned, "known": known, "used": int(used)}]), day), f.OUT / "live_days.csv")
    if not used:
        return False
    t, n, month = f.trips(d, stations), f.days(d, dutch), day[:7]
    t = t[t["date"].eq(day)].merge(f.read("routes.csv"), left_on=["code", "code_to"], right_on=["from_code", "to_code"])  # regular routes only
    types = f.numbered(f.read("types.csv"), t, ["type"], "type_no")
    write_csv(types, f.OUT / "types.csv")
    t = t.merge(types, on="type")[["date", "route", "minute", "type_no", "delay", "cancelled"]]
    write_csv(put(f"days_live_{month}.csv", n[n["date"].eq(day)], day), f.OUT / f"days_live_{month}.csv")
    put(f"trips_live_{month}.csv.gz", t, day).to_csv(f.OUT / f"trips_live_{month}.csv.gz", index=False, lineterminator="\n", compression={"method": "gzip", "mtime": 0})
    print(f"{day}: {len(t)} trips")
    return True


def artifacts(prefix, since, until):
    """Files saved by earlier runs, from GitHub."""
    api, head = f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/actions/artifacts", {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}"}
    page = 0
    while page := page + 1:
        found = http("GET", api, headers=head, params={"per_page": 100, "page": page}).json()["artifacts"]
        for a in found:
            if a["name"].startswith(prefix) and not a["expired"] and since <= pd.Timestamp(a["created_at"]) <= until:
                with zipfile.ZipFile(io.BytesIO(http("GET", a["archive_download_url"], headers=head).content)) as z:
                    for n in z.namelist():
                        yield n.rsplit("/", 1)[-1], z.read(n)
        if not found or pd.Timestamp(found[-1]["created_at"]) < since:
            return


def main():
    now = pd.Timestamp.now(tz=f.ZONE)
    today, day = now.normalize(), (now.normalize() - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    # Save the timetable as it is today: tomorrow this job needs it for today's trains
    plan, st = timetable(zipfile.ZipFile(io.BytesIO(http("GET", TIMETABLE).content)), [(today + pd.Timedelta(days=k)).strftime("%Y%m%d") for k in (-2, -1, 0, 1)])
    RAW.mkdir(parents=True, exist_ok=True)
    version = today.strftime("%Y%m%d")
    plan = plan.assign(version=version)
    plan.to_csv(RAW / f"plan_{version}.csv.gz", index=False)
    st.to_csv(RAW / f"stops_{version}.csv", index=False)

    old = dict(artifacts("timetable-", today - pd.Timedelta(days=4), today))
    text = {"trip_id": str, "date": str, "version": str}
    plans = [pd.read_csv(io.BytesIO(b), compression="gzip", dtype=text) for n, b in old.items() if n.startswith("plan_")]
    need = [(today - pd.Timedelta(days=k)).strftime("%Y%m%d") for k in (1, 2)]  # trains of the day before also run after midnight
    p = pd.concat([best_version(pd.concat([plan, *plans]), date) for date in need])
    stops = pd.concat([st, *[pd.read_csv(io.BytesIO(b), dtype=str) for n, b in old.items() if n.startswith("stops_")]]).drop_duplicates("stop_id")
    files = [(n, gzip.decompress(b)) for n, b in artifacts("trains-", today - pd.Timedelta(days=1), now) if n.endswith(".pb.gz")]
    if not files:
        print(f"{day}: no live files")
        return
    live = live_stops(last_seen(files))
    print(f"{len(files)} live files, {live['trip_id'].nunique()} trains")
    d = join(p, live[live["date"].isin(need)], stops)
    s = pd.read_csv(io.BytesIO(http("GET", f.STATIONS).content))
    if add_day(day, d, pd.read_csv(ROOT / "config" / "train_stations.csv"), set(s.loc[s["country"].eq("NL"), "code"].str.upper())):
        f.write_lists("live")


if __name__ == "__main__":
    sys.exit(main())
