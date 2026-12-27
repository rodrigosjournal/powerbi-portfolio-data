"""ASML Tracker: is ASML doing what was expected? Three files in data/asml, all from public sources.

  fact_statement.csv  one row per quarter, EUR millions: costs, cash flow and customer payments in advance (SEC, 6-K)
  fact_outlook.csv    one row per release and period: what ASML itself expects for sales and gross margin (SEC, 6-K)
  fact_rate.csv       one row per month: German 10-year government bond yield (ECB)

If a source fails or looks wrong, the old file is kept. Forecasts made by the reader are not stored here.
"""
import re
import sys
import time

import pandas as pd
from lxml import html

from common import http, write_csv
from fetch_asml import ASML, OUT
from fetch_macro import sdmx_csv

FIRST_RELEASE = pd.Timestamp("2023-01-01")  # its table starts at the last quarter of 2021
FIRST_QUARTER = pd.Timestamp("2022-03-31")  # the quarter before it includes the sale of a subsidiary
RATE = "https://data-api.ecb.europa.eu/service/data/IRS/M.DE.L.L40.CI.0000.EUR.N.Z"

# Row in the quarterly tables: (column, sign). Costs and investments are printed as negative numbers.
LINES = {r"Research and development(?: \(R&D\))? costs": ("rd", -1),
         r"Selling, general and administrative(?: \(SG&A\))? costs": ("sga", -1),
         r"Income from operations(?! as)": ("operating_profit", 1),
         r"Contract liabilities": ("paid_in_advance_long", 1),
         r"Net cash provided by (?:\(used in\) )?operating activities": ("operating_cash_flow", 1),
         r"Purchase of property, plant and equipment": ("capex", -1)}
NUMBER = r"\(?-?[\d,]+\.\d\)?|—"
RANGE = r"between €\s?([\d.]+) billion and €\s?([\d.]+) billion"
MARGIN = r"[^.•]{0,20}?gross margin (?:of )?(?:between ([\d.]+)% and ([\d.]+)%|(?:of )?around ([\d.]+)%)"


def text_of(page):
    return " ".join(html.fromstring(page).text_content().replace("\xa0", " ").split())


def newest_quarter(filed):
    """A release in January is about the quarter that ended in December, and so on."""
    d = pd.Timestamp(filed)
    return pd.Timestamp(d.year, d.month, 1) - pd.Timedelta(days=1) if d.month in (1, 4, 7, 10) else None


def value(cell):
    if cell == "—":
        return 0.0
    v = float(cell.strip("()").replace(",", ""))
    return -v if cell.startswith("(") else v


def read_statements(text, newest):
    """The tables with five quarters. {quarter end: {column: value}}"""
    ends = pd.date_range(end=newest, periods=5, freq="QE")
    out = {e: {} for e in ends}
    for label, (column, sign) in LINES.items():
        rows = re.findall(rf"{label}\s*((?:(?:{NUMBER})\s*){{5}})(?!\s*(?:{NUMBER}))", text)
        if not rows:
            raise ValueError(f"{newest.date()}: no row with five quarters for {column}")
        for end, cell in zip(ends, re.findall(NUMBER, rows[-1])):
            out[end][column] = sign * value(cell)
    return out


def read_outlook(text, filed):
    """ASML's own outlook, from the headlines of a release."""
    rows = {}
    for m in re.finditer(rf"(?:(Q[1-4]) |[Ff]ull-year )?(20\d\d) total net sales (?:is |are )?(?:to be |expected to be )?"
                         rf"{RANGE}(?:,? (?:and|with)(?: a)?{MARGIN})?", text):
        quarter, year, low, high, m_low, m_high, m_one = m.groups()
        period = f"{quarter or 'FY'} {year}"
        row = {"release_date": filed, "period": period, "sales_low": float(low) * 1000, "sales_high": float(high) * 1000,
               "margin_low": float(m_low or m_one) / 100 if m_low or m_one else None,
               "margin_high": float(m_high or m_one) / 100 if m_high or m_one else None}
        if period not in rows or (rows[period]["margin_low"] is None and row["margin_low"] is not None):
            rows[period] = row
    return list(rows.values())


def releases(since):
    """(date, page) of every document in the quarterly press releases after a date."""
    sub = http("GET", f"https://data.sec.gov/submissions/CIK{ASML:010d}.json").json()["filings"]
    lists = [sub["recent"]] + [http("GET", f"https://data.sec.gov/submissions/{f['name']}").json()
                               for f in sub["files"] if f["filingTo"] >= str(since.date())]
    df = pd.concat([pd.DataFrame(x)[["form", "filingDate", "accessionNumber"]] for x in lists])
    d = pd.to_datetime(df["filingDate"])
    df = df[(df["form"] == "6-K") & (d > since) & d.dt.month.isin([1, 4, 7, 10]) & (d.dt.day >= 10)]
    for date, acc in sorted(zip(df["filingDate"], df["accessionNumber"])):
        base = f"https://www.sec.gov/Archives/edgar/data/{ASML}/{acc.replace('-', '')}"
        for f in http("GET", f"{base}/index.json").json()["directory"]["item"]:
            name = f["name"].lower()
            if name.endswith((".htm", ".html")) and "index" not in name and not re.fullmatch(r"r\d+\.htm", name):
                yield date, f["name"], http("GET", f"{base}/{f['name']}").content
                time.sleep(0.2)


def fetch_releases(old_s, old_o):
    since = pd.Timestamp(old_o["release_date"].max()) if len(old_s) and len(old_o) else FIRST_RELEASE
    quarters, outlook = {}, []
    for date, name, page in releases(since):
        text = text_of(page)
        if "Quarterly Summary" in text and "Contract liabilities" in text:
            for end, row in read_statements(text, newest_quarter(date)).items():
                quarters[end] = row  # a newer release can correct an older quarter
            print(f"{date} {name}: statements to {newest_quarter(date).date()}")
        elif "VELDHOVEN" in text:
            found = read_outlook(text, date)
            outlook += [r for r in found if r not in outlook]
            print(f"{date} {name}: outlook {[r['period'] for r in found]}")
    s = pd.DataFrame.from_dict(quarters, orient="index").rename_axis("quarter_end").reset_index()
    s = pd.concat([x for x in (old_s, s) if len(x)]).drop_duplicates("quarter_end", keep="last").sort_values("quarter_end")
    o = pd.concat([x for x in (old_o, pd.DataFrame(outlook)) if len(x)])
    o = o.drop_duplicates(["release_date", "period"], keep="last").sort_values(["release_date", "period"])
    s = s[s["quarter_end"] >= FIRST_QUARTER]
    return s.reset_index(drop=True), o.reset_index(drop=True)


def check_statements(s, quarter, today):
    ends = pd.date_range(s["quarter_end"].min(), s["quarter_end"].max(), freq="QE")
    if list(ends) != list(s["quarter_end"]) or s.isna().any().any():
        raise ValueError("A quarter or a value is missing")
    if (today - ends[-1]).days > 125:
        raise ValueError(f"Stale, last quarter is {ends[-1].date()}")
    j = s.merge(quarter, on="quarter_end")  # gross profit minus costs must give the operating profit
    gap = (j["gross_profit"] - j["rd"] - j["sga"] - j["operating_profit"]).abs()
    if len(j) < 5 or (gap > 2).any():
        raise ValueError(f"Costs do not match the operating profit: {gap.max():.0f}")


def check_outlook(o, quarter):
    if o.empty or not (o["sales_low"] <= o["sales_high"]).all() or o["sales_high"].max() > 200_000:
        raise ValueError("Outlook missing or outside its range")
    if not o["margin_low"].dropna().between(.3, .75).all():
        raise ValueError("Outlook margin outside its range")
    newest = pd.Timestamp(o["release_date"].max())
    if newest < quarter["quarter_end"].max():
        raise ValueError(f"No outlook found after {newest.date()}")


def main(today=None):
    today = today or pd.Timestamp.now()
    failed = 0
    try:
        quarter = pd.read_csv(OUT / "fact_quarter.csv", parse_dates=["quarter_end"])
        ps, po = OUT / "fact_statement.csv", OUT / "fact_outlook.csv"
        old_s = pd.read_csv(ps, parse_dates=["quarter_end"]) if ps.exists() else pd.DataFrame()
        old_o = pd.read_csv(po) if po.exists() else pd.DataFrame()
        s, o = fetch_releases(old_s, old_o)
        print(s.to_string(), o.to_string(), sep="\n")
        check_statements(s, quarter, today)
        check_outlook(o, quarter)
        write_csv(s, ps), write_csv(o, po)
        print(f"ASML statements OK  rows={len(s)}  outlook rows={len(o)}")
    except Exception as e:
        print("ASML statements FAILED ", type(e).__name__, str(e)[:2000])
        failed = 1
    try:
        r = sdmx_csv(RATE, {"startPeriod": "2018-01", "format": "csvdata"})
        if r.empty or not r.between(-2, 15).all() or (today - r.index[-1]).days > 100:
            raise ValueError("Rate missing, stale or outside its range")
        write_csv(r.rename("de_10y").rename_axis("month").reset_index(), OUT / "fact_rate.csv")
        print(f"German 10-year rate OK  latest={r.index[-1].date()} {r.iloc[-1]}")
    except Exception as e:
        print("German 10-year rate FAILED ", type(e).__name__, str(e)[:500])
        failed = 1
    return failed


if __name__ == "__main__":
    sys.exit(main())
