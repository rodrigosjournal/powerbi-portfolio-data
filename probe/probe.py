"""One-time look at free train data. Side branch only."""
import sys, collections, time
from pathlib import Path
import requests
from google.transit import gtfs_realtime_pb2 as g
H = {"User-Agent": "powerbi-portfolio-data/1.0 (rodrigofloresayala.com; contact@rodrigofloresayala.com)"}
out = Path("probe/out"); out.mkdir(parents=True, exist_ok=True)
def get(u, **k):
    try:
        r = requests.get(u, headers=H, timeout=60, **k); print(r.status_code, u, len(r.content), r.headers.get("last-modified")); return r
    except Exception as e: print("FAILED", u, str(e)[:160])
for u in ["http://gtfs.ovapi.nl/", "http://gtfs.ovapi.nl/README", "http://gtfs.ovapi.nl/nl/"]:
    r = get(u)
    if r is not None and r.ok: print(r.text[:2500])
r = get("http://gtfs.ovapi.nl/nl/trainUpdates.pb")
if r is not None and r.ok:
    (out / "trainUpdates.pb").write_bytes(r.content)
    f = g.FeedMessage(); f.ParseFromString(r.content)
    print("made", time.strftime("%F %T", time.gmtime(f.header.timestamp)), "entities", len(f.entity))
    c = collections.Counter(); days = collections.Counter(); past = 0; now = f.header.timestamp
    for e in f.entity:
        t = e.trip_update; days[t.trip.start_date] += 1; c[t.trip.schedule_relationship] += 1
        past += sum(1 for s in t.stop_time_update if 0 < s.departure.time < now)
    print("days", days, "trip status", c, "stops already passed", past)
    for e in f.entity[:2]: print(str(e)[:1800])
for u in ["http://gtfs.ovapi.nl/nl/gtfs-nl.zip"]:
    try:
        r = requests.head(u, headers=H, timeout=60, allow_redirects=True); print("HEAD", r.status_code, u, r.headers.get("content-length"), r.headers.get("last-modified"))
    except Exception as e: print("FAILED", u, str(e)[:160])
for m in ("2026-11", "2026-12"):
    for u in (f"https://opendata.rijdendetreinen.nl/public/services/services-{m}.csv.gz",):
        try:
            r = requests.head(u, headers=H, timeout=60); print("HEAD", r.status_code, u, r.headers.get("content-length"), r.headers.get("last-modified"))
        except Exception as e: print("FAILED", u, str(e)[:160])
