"""Train data: save the live file of all Dutch trains (OVapi, GTFS-Realtime). Finished trains stay in it for about an hour."""
import gzip
import time
from pathlib import Path

from common import http

URL = "http://gtfs.ovapi.nl/nl/trainUpdates.pb"

if __name__ == "__main__":
    data = http("GET", URL).content
    if len(data) < 10_000:
        raise SystemExit(f"Only {len(data)} bytes: not saved")
    out = Path("raw/trains")
    out.mkdir(parents=True, exist_ok=True)
    name = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    (out / f"{name}.pb.gz").write_bytes(gzip.compress(data))
    print(name, len(data))
