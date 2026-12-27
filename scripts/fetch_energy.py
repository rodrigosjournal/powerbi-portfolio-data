"""Energy Cost Monitor: Dutch electricity prices and production. Files in data/energy, from Energy-Charts (no key needed).

  price_YYYY.csv       one row per price: 1 hour until 30 September 2025, 15 minutes since then
  production_YYYY.csv  one row per hour: electricity made per source, and the demand ("load"), in MWh
  latest.csv           today and tomorrow only, a small copy for the phone page on the website
  updated.csv          when prices and production were last fetched without errors, and the last date they cover
  gaps.csv             every hour that is missing or incomplete. Gaps are listed, never filled in

Dates and hours are Dutch local time, so a day has 23 or 25 hours when the clock changes. timestamp_utc is always unique.
The job updates the last days. If the history is not complete yet, it fetches everything (about 25 minutes, because of the limit).
"""
import json
import sys
import time

import pandas as pd
import requests

from common import HEADERS, ROOT, write_csv

API = "https://api.energy-charts.info/v2/"
OUT = ROOT / "data" / "energy"
RAW = ROOT / "raw"  # kept with the run on GitHub, not in the repository
ZONE = "Europe/Amsterdam"
PAUSE = 31          # the API allows 2 requests per minute per endpoint
HISTORY = {"price": "2019-01-01", "production": "2025-01-01"}
OVERLAP = 7         # days fetched again, because recent production figures are corrected

SOURCES = {"Nuclear": "nuclear", "Biomass": "biomass", "Fossil hard coal": "coal", "Fossil gas": "gas", "Others": "other",
           "Waste": "waste", "Wind offshore": "wind_sea", "Wind onshore": "wind_land", "Solar": "sun"}
DEMAND = {"Load": "demand"}
NOT_PRODUCTION = {"Cross border electricity trading", "Residual load", "Renewable share of load", "Renewable share of generation"}


def fetch(endpoint, tries=5, **params):
    """One answer as JSON. Waits as long as the server asks when we are too fast."""
    for attempt in range(1, tries + 1):
        r = None
        try:
            r = requests.get(API + endpoint, params=params, headers=HEADERS, timeout=120)
        except requests.RequestException:
            if attempt == tries:
                raise
        if r is not None and r.status_code == 200:
            time.sleep(PAUSE)
            return r.json()
        if r is not None and r.status_code != 429 and r.status_code < 500:
            raise RuntimeError(f"HTTP {r.status_code} from {endpoint} {params}: {r.text[:150]}")
        wait = (r.headers.get("Retry-After", "") if r is not None else "")
        time.sleep(int(wait) + 1 if wait.isdigit() else PAUSE * attempt)
    raise RuntimeError(f"{endpoint} {params}: no answer after {tries} tries")


def check_license(answer):
    """Only data with an open license may be published."""
    text = str(answer.get("license") or "")
    if "CC BY 4.0" not in text:
        raise ValueError(f"No open license: {text[:150]!r}")
    return text


def clean_name(name):
    return name.replace("(%)", "").strip()


def to_frame(answer):
    """One row per timestamp (UTC), one column per series, named as in the source."""
    names = {str(s["id"]): clean_name(s["name"]) for s in answer["series"]}
    rows = answer.get("data") or []
    df = pd.DataFrame([{names.get(str(k), str(k)): v for k, v in r["values"].items()} for r in rows],
                      index=pd.DatetimeIndex(pd.to_datetime([r["timestamp"] for r in rows], utc=True)), columns=list(names.values()))
    if df.index.duplicated().any():
        raise ValueError(f"Duplicate timestamps: {list(df.index[df.index.duplicated()][:3])}")
    return df.astype("float64").sort_index()


def local_columns(index):
    here = index.tz_convert(ZONE)
    return pd.DataFrame({"timestamp_utc": index.strftime("%Y-%m-%dT%H:%M:%SZ"), "date": here.strftime("%Y-%m-%d"),
                         "hour": here.hour, "minute": here.minute}, index=index)


def interval_hours(index):
    """Length of each interval in hours: the most common step of that day, so that a gap is not mistaken for a longer interval."""
    step = pd.Series(index[1:] - index[:-1], index=index[:-1]).dt.total_seconds() / 3600
    step = step.reindex(index)
    day = index.tz_convert(ZONE).strftime("%Y-%m-%d")
    usual = step.where(step.isin([0.25, 1.0])).groupby(day).agg(lambda x: x.mode().iloc[0] if x.notna().any() else float("nan"))
    if usual.isna().any():
        raise ValueError(f"Interval length unknown on {list(usual[usual.isna()].index)[:5]}")
    return pd.Series(usual.reindex(day).values, index=index)


def price_table(df):
    if df.shape[1] != 1:
        raise ValueError(f"Expected one price series, got {list(df.columns)}")
    s = df.iloc[:, 0].dropna()
    if s.index.duplicated().any():
        raise ValueError("Duplicate prices")
    if len(s) and (s.min() < -600 or s.max() > 5000):  # market limits are -500 and 4,000 or 5,000 euros
        raise ValueError(f"Price outside the market limits: {s.min()} to {s.max()}")
    out = local_columns(s.index)
    out["price_eur_mwh"] = s.round(2)
    out["interval_hours"] = interval_hours(s.index)
    return out.reset_index(drop=True)


def production_table(df):
    """MWh per hour. An hour counts only if every part of it is there, for that source."""
    unknown = set(df.columns) - set(SOURCES) - set(DEMAND) - NOT_PRODUCTION
    if unknown:
        raise ValueError(f"New series, decide what they are first: {sorted(unknown)}")
    if df.index.duplicated().any():
        raise ValueError("Duplicate production")
    df = df[[c for c in df.columns if c in SOURCES or c in DEMAND]].rename(columns={**SOURCES, **DEMAND})
    df = df.reindex(columns=[*SOURCES.values(), *DEMAND.values()])
    steps = interval_hours(df.index)
    hour = df.index.floor("h")
    mwh = df.mul(steps, axis=0).groupby(hour).sum(min_count=1)
    covered = df.notna().mul(steps, axis=0).groupby(hour).sum()
    mwh = mwh.where((covered - 1).abs() < 1e-9).dropna(how="all").round(1)
    if (mwh.drop(columns="demand") < -50).any().any():
        raise ValueError("Negative production")
    return pd.concat([local_columns(mwh.index).drop(columns="minute"), mwh], axis=1).reset_index(drop=True)


def merge(old, new):
    """New values replace old ones. An empty new value never removes an old one, and no row is deleted."""
    if old.empty:
        return new
    both = new.set_index("timestamp_utc").combine_first(old.set_index("timestamp_utc")).sort_index()
    whole = {c: int for c in ("hour", "minute") if c in new}
    return both.reset_index()[list(new.columns)].astype(whole)


def load(kind):
    files = sorted(OUT.glob(f"{kind}_*.csv"))
    return pd.concat([pd.read_csv(f) for f in files], ignore_index=True) if files else pd.DataFrame()


def save(kind, df):
    for year, part in df.groupby(df["date"].str[:4]):
        write_csv(part, OUT / f"{kind}_{year}.csv")


def expected_hours(day):
    start = pd.Timestamp(day, tz=ZONE)
    return round((pd.Timestamp(day + pd.Timedelta(days=1)).tz_localize(ZONE) - start).total_seconds() / 3600)


def find_gaps(prices, production, yesterday):
    """Days that do not add up to 23, 24 or 25 hours, and sources with empty hours."""
    out = []
    def compare(table, hours, last):
        if hours.empty:
            return
        for day in pd.date_range(hours.index.min(), last):
            key, want = day.strftime("%Y-%m-%d"), expected_hours(day)
            have = float(hours.get(key, 0))
            if abs(have - want) > 1e-6:
                out.append({"table": table, "date": key, "hours_expected": want, "hours_found": round(have, 2)})
    if len(prices):
        compare("price", prices.groupby("date")["interval_hours"].sum(), max(prices["date"].max(), yesterday))
    if len(production):
        for c in [*SOURCES.values(), *DEMAND.values()]:
            compare(c, production.dropna(subset=[c]).groupby("date")[c].size(), yesterday)
    return pd.DataFrame(out, columns=["table", "date", "hours_expected", "hours_found"]).sort_values(["date", "table"])


def chunks(first, last, months):
    start = first
    while start <= last:
        end = min(start + pd.DateOffset(months=months) - pd.Timedelta(days=1), last)
        yield start, end
        start = end + pd.Timedelta(days=1)


def download(endpoint, first, last, months, **params):
    parts = []
    for a, b in chunks(first, last, months):
        answer = fetch(endpoint, start=f"{a:%Y-%m-%d}", end=f"{b:%Y-%m-%d}", **params)
        RAW.mkdir(exist_ok=True)
        (RAW / f"{endpoint}_{a:%Y%m%d}_{b:%Y%m%d}.json").write_text(json.dumps(answer))
        license_text = check_license(answer)
        df = to_frame(answer)
        print(f"{endpoint} {a:%Y-%m-%d} to {b:%Y-%m-%d}: {len(df)} rows, {license_text}")
        parts.append(df)
    df = pd.concat(parts)
    return df[~df.index.duplicated(keep="last")]


def first_day(kind, old, today):
    start = pd.Timestamp(HISTORY[kind])
    if old.empty or pd.Timestamp(old["date"].min()) > start:
        return start
    return min(pd.Timestamp(old["date"].max()), today) - pd.Timedelta(days=OVERLAP)


def latest_hours(prices, today):
    """Average price per hour for today and later."""
    p = prices[prices["date"] >= f"{today:%Y-%m-%d}"]
    p = p.assign(w=p["price_eur_mwh"] * p["interval_hours"]).groupby(["date", "hour"], as_index=False)[["w", "interval_hours"]].sum()
    return pd.DataFrame({"date": p["date"], "hour": p["hour"], "price_eur_kwh": (p["w"] / p["interval_hours"] / 1000).round(5)})


def note_update(old, kind, df, now):
    """Only a successful fetch changes the time, so an old time on the dashboard means old data."""
    row = pd.DataFrame([{"table": kind, "updated_utc": now.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ"),
                         "updated_dutch_time": now.tz_convert(ZONE).strftime("%Y-%m-%d %H:%M"), "data_until": df["date"].max()}])
    rest = old[old["table"] != kind] if len(old) else old
    return pd.concat([rest, row]).sort_values("table").reset_index(drop=True)


def main():
    today = pd.Timestamp.now(tz=ZONE).tz_localize(None).normalize()
    yesterday = f"{today - pd.Timedelta(days=1):%Y-%m-%d}"
    failed = []
    jobs = [("price", today + pd.Timedelta(days=1), 6, "price", {"bzn": "NL"}, price_table),
            ("production", today, 1, "public_power", {"country": "nl"}, production_table)]
    for kind, last, months, endpoint, params, table in jobs:
        try:
            old = load(kind)
            first = first_day(kind, old, today)
            new = table(download(endpoint, first, last, months, **params))
            if new.empty:
                raise ValueError("no data")
            df = merge(old, new)
            if len(df) < len(old):
                raise ValueError(f"{len(df)} rows, previously {len(old)}")
            save(kind, df)
            if kind == "price":
                write_csv(latest_hours(df, today), OUT / "latest.csv")
            log = OUT / "updated.csv"
            write_csv(note_update(pd.read_csv(log) if log.exists() else pd.DataFrame(), kind, df, pd.Timestamp.now(tz="UTC")), log)
            print(f"{kind}: {len(df)} rows, {df['date'].min()} to {df['date'].max()}")
        except Exception as e:  # keep the old file, report at the end
            failed.append(kind)
            print(f"{kind} FAILED: {type(e).__name__}: {str(e)[:300]}")
    gaps = find_gaps(load("price"), load("production"), yesterday)
    write_csv(gaps, OUT / "gaps.csv")
    print(f"gaps: {len(gaps)}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
