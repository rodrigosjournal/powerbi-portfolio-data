"""One-time look: price index per region. Side branch only."""
import sys
from pathlib import Path
sys.path.insert(0, "scripts")
from common import http
r = http("GET", "https://opendata.cbs.nl/ODataApi/OData/85819NED/TypedDataSet", params={"$filter": "substringof('2024KW',Perioden) or substringof('2025KW',Perioden) or substringof('2026KW',Perioden)"})
Path("probe/out/corop.json").write_bytes(r.content); print("ok", len(r.json()["value"]), r.json()["value"][-1])
