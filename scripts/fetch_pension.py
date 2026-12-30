"""Pension funds in the old Dutch system, per quarter, from the DNB Statistics API (CC BY 4.0).
Writes data/pension only when DNB has published something new and every check passes."""
import sys
import time
from datetime import date

import pandas as pd

from common import ROOT, http, redact, secret, write_csv

URL = "https://api.dnb.nl/statisticsdata/v2026061000/individual-pension-fund-data-ftk-quarter"
OUT = ROOT / "data" / "pension"
POLICY, REQUIRED = "Policy funding ratio (in percentages)", "Required funding ratio (in percentages)"
TOO_HIGH = 300  # percent


def get_page(page):
    return http("GET", URL, headers={"Ocp-Apim-Subscription-Key": secret("DNB_API_KEY"), "Accept": "application/json"},
                params={"page": page, "pageSize": 2000}).json()


def get_all(first, pause=2.2):
    """All pages. DNB allows 30 calls per minute."""
    rows, answer = list(first["records"]), first
    while answer["_metadata"]["hasMorePages"]:
        time.sleep(pause)
        answer = get_page(answer["_metadata"]["page"] + 1)
        rows += answer["records"]
    if len(rows) != first["_metadata"]["totalCount"]:
        raise ValueError(f"{len(rows)} rows, but DNB announced {first['_metadata']['totalCount']}")
    return rows


def tidy(rows):
    df = pd.DataFrame(rows).rename(columns={"pensionFund": "fund", "instrument": "measure"})
    day = pd.to_datetime(df["period"].str[:10])
    if not day.dt.is_quarter_end.all():
        raise ValueError("A period is not the end of a quarter")
    df["quarter"] = day.dt.year.astype(str) + "Q" + day.dt.quarter.astype(str)
    df = df[["fund", "measure", "quarter", "value"]].dropna(subset=["value"])
    return df.sort_values(["fund", "measure", "quarter"]).reset_index(drop=True)


def check(df, old=None):
    """Raise if the table looks wrong, so that bad data never replaces good data."""
    if df[["fund", "measure", "quarter"]].isna().any().any():
        raise ValueError("A fund, measure or quarter is missing")
    if df.duplicated(["fund", "measure", "quarter"]).any():
        raise ValueError("The same fund, measure and quarter appears twice")
    if missing := {POLICY, REQUIRED} - set(df["measure"]):
        raise ValueError(f"Measures not found: {sorted(missing)}")
    if old is not None:
        if len(df) < 0.95 * len(old):
            raise ValueError(f"{len(df)} rows, previously {len(old)}")
        if df["quarter"].max() < old["quarter"].max():
            raise ValueError(f"Last quarter {df['quarter'].max()}, previously {old['quarter'].max()}")


def below_required(df):
    """The same answer as the first query on the website: funds below their required ratio in the last quarter."""
    last = df[df["quarter"] == df["quarter"].max()]
    wide = last[last["measure"].isin([POLICY, REQUIRED])].pivot(index="fund", columns="measure", values="value").dropna()
    wide = wide.rename(columns={POLICY: "policy_ratio", REQUIRED: "required_ratio"})[["policy_ratio", "required_ratio"]].reset_index()
    wide = wide[wide["policy_ratio"] < wide["required_ratio"]].copy()
    wide["result"] = (wide["required_ratio"] > TOO_HIGH).map({True: "Value looks wrong", False: "Below required"})
    return wide.sort_values(["result", "fund"])


def removal_is_near(meta, today):
    """DNB replaces old versions of the API and says when. Fail 60 days before, so that GitHub sends an e-mail."""
    end = meta.get("expectedRemovalDate")
    return bool(end) and (date.fromisoformat(end[:10]) - today).days < 60


def main():
    first = get_page(1)
    meta = first["_metadata"]
    release, table, info = meta["lastReleaseDate"][:10], OUT / "pension_funds.csv", OUT / "updated.csv"
    known = pd.read_csv(info, dtype=str).iloc[0] if info.exists() else {}
    if known.get("dnb_release") == release and known.get("rows") == str(meta["totalCount"]):
        print("Nothing new since", release)
    else:
        df = tidy(get_all(first))
        check(df, pd.read_csv(table) if table.exists() else None)
        write_csv(df, table)
        write_csv(below_required(df), OUT / "below_required.csv")
        write_csv(pd.DataFrame([{"dnb_release": release, "data_until": df["quarter"].max(), "rows": len(df)}]), info)
        print("Written:", len(df), "rows until", df["quarter"].max())
    if removal_is_near(meta, date.today()):
        raise RuntimeError(f"DNB removes this version of the API on {meta['expectedRemovalDate'][:10]}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        sys.exit(f"pension FAILED: {redact(f'{type(e).__name__}: {e}')}")
