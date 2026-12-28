"""Look at the timetable file (GTFS) next to the live files. Side branch only."""
import io, os, zipfile, csv, sys
from pathlib import Path
import pandas as pd, requests
H = {"User-Agent": "powerbi-portfolio-data/1.0 (rodrigofloresayala.com; contact@rodrigofloresayala.com)"}
out = Path("probe/out"); out.mkdir(parents=True, exist_ok=True)
for p in out.glob("*"): p.unlink()
print(requests.get("http://gtfs.ovapi.nl/nl/", headers=H, timeout=60).text[:3000])
r = requests.get("http://gtfs.ovapi.nl/nl/gtfs-nl.zip", headers=H, timeout=900); r.raise_for_status()
print({k: v for k, v in r.headers.items() if k in ("Last-Modified", "ETag", "Content-Length")})
z = zipfile.ZipFile(io.BytesIO(r.content))
print([(i.filename, i.file_size) for i in z.infolist()])
rd = lambda n, **k: pd.read_csv(z.open(n), dtype=str, **k)
print(rd("feed_info.txt").T.to_string()); a = rd("agency.txt"); print(a.to_string())
ro = rd("routes.txt"); ro = ro[ro.route_type.isin(["2"]) | ro.route_type.str.startswith("1", na=False) & (ro.route_type.str.len() == 3)]
print(ro.groupby(["agency_id", "route_type"]).size()); ro.to_csv(out / "routes.csv", index=False)
t = rd("trips.txt"); t = t[t.route_id.isin(ro.route_id)]; print(len(t), t.head(3).T.to_string())
cd = rd("calendar_dates.txt"); cd = cd[cd.date.isin(["20261227", "20261228", "20261229"])]
t = t[t.service_id.isin(cd.service_id)]; t.to_csv(out / "trips.csv.gz", index=False); cd[cd.service_id.isin(t.service_id)].to_csv(out / "dates.csv", index=False)
ids = set(t.trip_id); keep = []
for c in pd.read_csv(z.open("stop_times.txt"), dtype=str, chunksize=2_000_000): keep.append(c[c.trip_id.isin(ids)])
s = pd.concat(keep); print(len(s), s.head(3).T.to_string()); s.to_csv(out / "stop_times.csv.gz", index=False)
st = rd("stops.txt"); st[st.stop_id.isin(s.stop_id)].to_csv(out / "stops.csv", index=False)
repo, tok = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"]; G = {"Authorization": f"Bearer {tok}"}
arts = requests.get(f"https://api.github.com/repos/{repo}/actions/artifacts?per_page=100", headers=G, timeout=60).json()["artifacts"]
for x in arts:
    if x["name"].startswith("trains-") and not x["expired"]:
        b = requests.get(x["archive_download_url"], headers=G, timeout=120); b.raise_for_status()
        zipfile.ZipFile(io.BytesIO(b.content)).extractall(out / "live")
print([(p.name, p.stat().st_size) for p in (out / "live").rglob("*") if p.is_file()])
