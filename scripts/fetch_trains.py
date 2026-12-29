"""Train Monitor: how often Dutch trains are on time. Files in data/trains, from the Rijden de Treinen archive (CC BY 4.0).

  trips_YYYY-MM.csv.gz  one row per direct train between two stations of config/train_stations.csv
  days_YYYY-MM.csv      one row per day: arrivals of all trains at Dutch stations, late and cancelled
  routes.csv, types.csv numbers used in the trips files, so that these stay small
  live_check.csv        how our own daily results (live_trains.py) compare with the archive, for days that are in both
  files.csv             the files above with their first and last day, so that Power BI knows what to read
  updated.csv           time of the last successful run and the last day in the data

The archive publishes a month in the first days of the next month. Until then live_trains.py adds the days one by one. Nothing is estimated: a train without a time is left out.
"""
import io
import sys

import pandas as pd

from common import ROOT, http, write_csv

ARCHIVE = "https://opendata.rijdendetreinen.nl/public/services/services-{}.csv.gz"
STATIONS = "https://opendata.rijdendetreinen.nl/public/stations/stations-2023-09.csv"
OUT = ROOT / "data" / "trains"
FIRST = "2026-09"
ZONE = "Europe/Amsterdam"
MAX_DELAY = 300  # minutes; a few trains carry the delay of the day before
MIN_TRIPS = 200  # a route with fewer direct trains in a month is a detour, not a regular route
NAMES = {"Service:RDT-ID": "id", "Service:Date": "service_date", "Service:Type": "type", "Stop:RDT-ID": "stop", "Stop:Station code": "code",
         "Stop:Arrival time": "arr", "Stop:Arrival delay": "arr_delay", "Stop:Arrival cancelled": "arr_cancelled",
         "Stop:Departure time": "dep", "Stop:Departure cancelled": "dep_cancelled"}


def true(s):
    return s.astype(str).str.lower().eq("true")


def clean(raw):
    d = raw[list(NAMES)].rename(columns=NAMES)
    return d[~d["type"].str.contains("bus|metro|taxi", case=False)]  # replacement buses are not trains


def trips(d, stations):
    """Every pair of stations a train serves in this order, with the delay at arrival."""
    d = d[d["code"].isin(stations["code"])]
    a = d.loc[d["dep"].notna(), ["id", "type", "stop", "code", "dep", "dep_cancelled"]]
    b = d.loc[d["arr"].notna(), ["id", "stop", "code", "arr_delay", "arr_cancelled"]]
    t = a.merge(b, on="id", suffixes=("", "_to"))
    t = t[(t["stop_to"] > t["stop"]) & (t["code_to"] != t["code"])].drop_duplicates(["id", "code", "code_to"])
    t["cancelled"] = (true(t["dep_cancelled"]) | true(t["arr_cancelled"])).astype(int)
    t = t[t["arr_delay"].le(MAX_DELAY)]
    t["delay"] = t["arr_delay"].astype(int).where(t["cancelled"].eq(0), 0)
    t["date"] = t["dep"].str[:10]
    t["minute"] = t["dep"].str[11:13].astype(int) * 60 + t["dep"].str[14:16].astype(int)
    return t[["date", "code", "code_to", "minute", "type", "delay", "cancelled"]]


def days(d, dutch):
    """Arrivals of all trains at Dutch stations. Late means at least 3, 5 or 15 minutes; a cancelled arrival is counted apart."""
    d = d[d["arr"].notna() & d["code"].isin(dutch) & d["arr_delay"].le(MAX_DELAY)]
    x = true(d["arr_cancelled"])
    late = {f"late{k}": (~x & d["arr_delay"].ge(k)).astype(int) for k in (3, 5, 15)}
    g = pd.DataFrame({"date": d["arr"].str[:10], "arrivals": 1, "cancelled": x.astype(int), **late}).groupby("date", as_index=False).sum()
    return g


def numbered(old, new, keys, name):
    """Give new values the next number. Existing numbers never change, because older files use them."""
    new = new[keys].drop_duplicates()
    if len(old):
        new = new.merge(old[keys], on=keys, how="left", indicator=True).query("_merge == 'left_only'")[keys]
    new = new.sort_values(keys).reset_index(drop=True)
    new.insert(0, name, range(len(old) + 1, len(old) + 1 + len(new)))
    return pd.concat([old, new], ignore_index=True)


def in_month(df, month):
    return df[df["date"].str[:7].eq(month)]


def read(name):
    p = OUT / name
    return pd.read_csv(p) if p.exists() else pd.DataFrame()


def add_month(month, stations, dutch):
    d = clean(pd.read_csv(io.BytesIO(http("GET", ARCHIVE.format(month)).content), compression="gzip", low_memory=False))
    t, n = in_month(trips(d, stations), month), in_month(days(d, dutch), month)
    size = t.groupby(["code", "code_to"])["date"].transform("size")
    t = t[size >= MIN_TRIPS]
    expected = pd.Period(month).days_in_month
    if n["date"].nunique() != expected or t["date"].nunique() != expected:
        raise ValueError(f"{month}: {n['date'].nunique()} days, expected {expected}")
    routes = numbered(read("routes.csv"), t.rename(columns={"code": "from_code", "code_to": "to_code"}), ["from_code", "to_code"], "route")
    types = numbered(read("types.csv"), t, ["type"], "type_no")
    t = t.merge(routes, left_on=["code", "code_to"], right_on=["from_code", "to_code"]).merge(types, on="type")
    t = t[["date", "route", "minute", "type_no", "delay", "cancelled"]].sort_values(["date", "route", "minute"])
    write_csv(routes, OUT / "routes.csv")
    write_csv(types, OUT / "types.csv")
    write_csv(n, OUT / f"days_{month}.csv")
    t.to_csv(OUT / f"trips_{month}.csv.gz", index=False, lineterminator="\n", compression={"method": "gzip", "mtime": 0})
    print(f"{month}: {len(t)} trips, {t['route'].nunique()} routes, {n['arrivals'].sum()} arrivals")


def replace_live(month):
    """The archive has the month now: compare our own daily results with it, then remove them."""
    live = OUT / f"trips_live_{month}.csv.gz"
    if live.exists():
        key = ["date", "route", "minute", "type_no"]
        a, b = (read(n).drop_duplicates(key, keep=False) for n in (f"trips_{month}.csv.gz", live.name))
        a = a[a["date"].isin(b["date"])]
        m = a.merge(b, on=key, how="outer", suffixes=("", "_live"), indicator=True)
        both = m["_merge"].eq("both")
        on_time = lambda x: m[f"delay{x}"].lt(3) & m[f"cancelled{x}"].eq(0)
        m = m.assign(archive=m["_merge"].ne("right_only"), live=m["_merge"].ne("left_only"), both=both, same_cancelled=both & m["cancelled"].eq(m["cancelled_live"]),
                     same_on_time=both & on_time("").eq(on_time("_live")), within_1_min=both & (m["delay"] - m["delay_live"]).abs().le(1))
        cols = ["archive", "live", "both", "same_cancelled", "same_on_time", "within_1_min"]
        check = m.groupby("date", as_index=False)[cols].sum()
        old = read("live_check.csv")
        write_csv(pd.concat([old, check], ignore_index=True), OUT / "live_check.csv")
        print(check.to_string())
    for p in (live, OUT / f"days_live_{month}.csv"):
        p.unlink(missing_ok=True)


def file_list():
    rows = []
    for p in sorted([*OUT.glob("trips_*.csv.gz"), *OUT.glob("days_*.csv")]):
        d = pd.read_csv(p, usecols=["date"])["date"]
        rows.append({"file": p.name, "kind": p.name.split("_")[0], "first": d.min(), "last": d.max()})
    files = pd.DataFrame(rows)
    # Our own daily results only count when they follow the archive: a gap of weeks would look like days without trains
    live = files["file"].str.contains("_live_")
    end = pd.Timestamp(files.loc[~live, "last"].max())
    return files[~live | pd.to_datetime(files["first"]).le(end + pd.Timedelta(days=4))].reset_index(drop=True)


def write_lists(source):
    """files.csv, and in updated.csv the row of this source."""
    files, now = file_list(), pd.Timestamp.now(tz=ZONE)
    write_csv(files, OUT / "files.csv")
    row = pd.DataFrame([{"table": source, "updated_utc": now.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ"),
                         "updated_dutch_time": now.strftime("%Y-%m-%d %H:%M"), "data_until": files.loc[files["kind"].eq("trips"), "last"].max()}])
    old = read("updated.csv")
    write_csv(pd.concat([old[old["table"].ne(source)] if len(old) else old, row], ignore_index=True).sort_values("table"), OUT / "updated.csv")


def months_to_do(months, stations, routes):
    """Months without a file. After a new station in the list: all months, because the old files do not have it."""
    new = len(routes) > 0 and not set(stations["code"]) <= set(routes["from_code"])
    return [m for m in months if new or not (OUT / f"trips_{m}.csv.gz").exists()]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    now = pd.Timestamp.now(tz=ZONE)
    stations = pd.read_csv(ROOT / "config" / "train_stations.csv")
    months = [str(p) for p in pd.period_range(FIRST, now.strftime("%Y-%m"), freq="M")[:-1]]
    todo = months_to_do(months, stations, read("routes.csv"))
    if todo:
        s = pd.read_csv(io.BytesIO(http("GET", STATIONS).content))
        dutch = set(s.loc[s["country"].eq("NL"), "code"].str.upper())
        for month in todo:
            try:
                add_month(month, stations, dutch)
                replace_live(month)
            except RuntimeError as e:  # the newest month is not published yet
                if month != todo[-1] or "404" not in str(e):
                    raise
                print(f"{month}: not published yet")
    write_lists("archive")


if __name__ == "__main__":
    sys.exit(main())
