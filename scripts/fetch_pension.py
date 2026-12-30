"""First look at the DNB Statistics API: does the key work, and what does the answer look like? Never prints the key."""
import json, os, requests

BASE = "https://api.dnb.nl/statisticsdata/v2026061000/individual-pension-fund-data-"
H = {"Ocp-Apim-Subscription-Key": os.environ["DNB_API_KEY"].strip(), "Accept": "application/json"}
for name in ("ftk-quarter", "wtp-quarter"):
    for q in ({}, {"page": 1, "pageSize": 3}, {"page": 1, "pageSize": 2000}):
        r = requests.get(BASE + name, headers=H, params=q, timeout=120)
        print(name, q, r.status_code, r.headers.get("content-type"), len(r.content))
        try:
            j = r.json()
            if isinstance(j, dict):
                print({k: (f"list of {len(v)}" if isinstance(v, list) else v) for k, v in j.items()})
                rows = next((v for v in j.values() if isinstance(v, list)), [])
            else:
                rows = j; print("list of", len(j))
            print(json.dumps(rows[:2]), "\n")
        except ValueError:
            print(r.text[:300], "\n")
