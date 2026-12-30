"""Shared helpers: HTTP with retries, secret-safe errors, checks and CSV output."""
import os
import re
import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
START = pd.Timestamp("2000-01-01")
HEADERS = {"User-Agent": "powerbi-portfolio-data/1.0 (rodrigofloresayala.com; contact@rodrigofloresayala.com)"}
SECRETS = ("BEA_API_KEY", "EIA_API_KEY", "DNB_API_KEY")


def secret(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Secret {name} is not set")
    return value


def redact(text):
    """Remove API keys, because error messages contain full URLs and end up in a public CSV."""
    text = str(text)
    for name in SECRETS:
        value = os.environ.get(name, "").strip()
        if value:
            text = text.replace(value, "***")
    text = re.sub(r"(?i)(api_key|userid)=[^&\s]+", r"\1=***", text)
    return " ".join(text.split())[:250]


def http(method, url, tries=4, headers=None, **kwargs):
    for attempt in range(1, tries + 1):
        try:
            r = requests.request(method, url, headers={**HEADERS, **(headers or {})}, timeout=60, **kwargs)
            if r.status_code == 429 or r.status_code >= 500:
                raise requests.HTTPError(f"HTTP {r.status_code} from {url}")
            if r.status_code >= 400:
                raise RuntimeError(f"HTTP {r.status_code} from {url}")  # no point retrying
            return r
        except requests.RequestException:
            if attempt == tries:
                raise
            time.sleep(2 ** attempt)


def tidy(dates, values):
    """Series indexed by date; missing markers such as '-' or 'NA' are dropped."""
    s = pd.Series(pd.to_numeric(pd.Series(list(values)), errors="coerce").values,
                  index=pd.DatetimeIndex(pd.to_datetime(list(dates))), dtype="float64")
    return s.dropna().sort_index()


def monthly_average(daily, today):
    """Average per month, keyed on the 1st. The unfinished current month is left out."""
    m = daily.resample("MS").mean().dropna()
    return m[m.index < today.replace(day=1)]


def check(s, cfg, old, today):
    """Raise if a series looks wrong, so that bad data never replaces good data."""
    sid = cfg["series_id"]
    if s.empty:
        raise ValueError(f"{sid}: no data")
    if s.index.duplicated().any():
        raise ValueError(f"{sid}: duplicate months")
    if s.min() < cfg["min_value"] or s.max() > cfg["max_value"]:
        raise ValueError(f"{sid}: value outside {cfg['min_value']} to {cfg['max_value']}")
    if s.index[0] > pd.Timestamp(cfg["first_by"] + "-01"):
        raise ValueError(f"{sid}: history starts late, at {s.index[0]:%Y-%m}")
    if (today - s.index[-1]).days > cfg["max_age_days"]:
        raise ValueError(f"{sid}: stale, last month is {s.index[-1]:%Y-%m}")
    if len(s) < len(old):
        raise ValueError(f"{sid}: {len(s)} rows, previously {len(old)}")


def write_csv(df, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    df.to_csv(tmp, index=False, lineterminator="\n")
    tmp.replace(path)
