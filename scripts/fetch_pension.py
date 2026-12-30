"""Second look at the DNB Statistics API: which address has the funds in the new system? Never prints the key."""
import os, time, requests

H = {"Ocp-Apim-Subscription-Key": os.environ["DNB_API_KEY"].strip(), "Accept": "application/json"}
B = "https://api.dnb.nl/statisticsdata/v2026061000/individual-pension-fund-data-"
for name in ("wtp", "quarter", "quarter-wtp", "wtp-quarterly", "wtp-schemes-quarter", "wtp-year", "ftk-quarter"):
    r = requests.get(B + name, headers=H, timeout=120)
    print(name, r.status_code, r.text[:230]); time.sleep(3)
