"""ASML Monitor: yearly results and capital spending, and ASML's quarters, all from the SEC.

Writes two files in data/asml:
  fact_annual.csv   one row per company and financial year, in millions of its own currency
  fact_quarter.csv  one row per ASML quarter, in EUR millions, read from its press releases (6-K)

ASML stopped publishing quarterly bookings after Q4 2025, so that column is empty from 2026.
If a source fails or looks wrong, the old file is kept.
"""
import re
import sys
import time

import pandas as pd
from lxml import etree, html

from common import ROOT, http, write_csv
from fetch_company import TAGS, fiscal_year

OUT = ROOT / "data" / "asml"
ASML = 937966
FIRST_YEAR = 2015  # one year before the first ratio, because ratios use average balances
FIRST_QUARTER = pd.Timestamp("2018-03-31")

COMPANIES = {  # name: (cik, role)
    "ASML": (937966, "ASML"), "Applied Materials": (6951, "Peer"), "Lam Research": (707549, "Peer"),
    "TSMC": (1046179, "Customer"), "Intel": (50863, "Customer"), "Micron": (723125, "Customer")}

PRETAX = ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
          "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"]
FULL = {"revenue": TAGS["revenue"], "ebit": TAGS["operating_income"], "pretax_income": PRETAX,
        "net_income": TAGS["net_income"], "assets": TAGS["assets"], "equity": TAGS["equity"]}
CAPEX = {"capex": TAGS["capex"] + ["PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities"]}

# Row name in the press release: column in the file.
ROWS = {"total net sales": "net_sales", "net sales": "net_sales", "installed base management sales": "installed_base_sales",
        "net bookings": "net_bookings", "backlog": "backlog", "gross profit": "gross_profit",
        "net income": "net_income"}


# ---------- Yearly results ----------

def yearly(facts, tags, currency):
    """One value per financial year from annual reports. The latest filing wins."""
    parts = []
    for tag in tags:
        rows = [r for r in facts.get(tag, {}).get("units", {}).get(currency, [])
                if r["form"] in ("10-K", "10-K/A", "20-F", "20-F/A")]
        df = pd.DataFrame(rows, columns=["start", "end", "val", "filed"])
        df["end"] = pd.to_datetime(df["end"])
        if df["start"].notna().any():
            df = df[(df["end"] - pd.to_datetime(df["start"])).dt.days.between(350, 380)]
        df = df.sort_values("filed").drop_duplicates("end", keep="last")
        parts.append(df.set_index("end")["val"].astype(float))
    t = pd.concat(parts, axis=1, sort=True)
    s = (t.max(axis=1) if tags is TAGS["revenue"] else t.bfill(axis=1).iloc[:, 0]).dropna().sort_index()
    s.index = [fiscal_year(d) for d in s.index]
    return s[~s.index.duplicated(keep="last")] / 1e6


def company_rows(name, role, facts):
    facts = facts.get("ifrs-full") or facts["us-gaap"]
    currency = {"ASML": "EUR", "TSMC": "TWD"}.get(name, "USD")
    wanted = CAPEX if role == "Customer" else {**FULL, **CAPEX}
    t = pd.DataFrame({k: yearly(facts, tags, currency) for k, tags in wanted.items()})
    t = t[t.index >= FIRST_YEAR]
    if t.empty or t.isna().any().any():
        raise ValueError(f"{name}: missing {t.isna().sum().to_dict()} in {list(t.index)}")
    if list(t.index) != list(range(t.index[0], t.index[-1] + 1)):
        raise ValueError(f"{name}: a year is missing, found {list(t.index)}")
    t = t.rename_axis("financial_year").reset_index()
    t.insert(0, "company", name), t.insert(1, "role", role), t.insert(3, "currency", currency)
    return t


def add_new_filings(cik, facts, tag=CAPEX["capex"][-1]):
    """The SEC data service can miss a new 20-F, so its capital spending is read from the filing itself."""
    rows = facts[tag]["units"]["TWD"]
    sub = http("GET", f"https://data.sec.gov/submissions/CIK{cik:010d}.json").json()["filings"]["recent"]
    for form, date, acc in zip(sub["form"], sub["filingDate"], sub["accessionNumber"]):
        if form == "20-F" and date > max(r["filed"] for r in rows):
            base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}"
            files = [f["name"] for f in http("GET", f"{base}/index.json").json()["directory"]["item"]]
            found = [f for f in files if f.endswith("_htm.xml")]
            print(f"TSMC 20-F of {date}: {found or files[:30]}")
            if found:
                rows += read_xbrl(http("GET", f"{base}/{found[0]}").content, tag, date)
                return


def read_xbrl(xml, tag, filed):
    root = etree.fromstring(xml)
    name = lambda e: etree.QName(e).localname
    periods = {}
    for c in root.iter("{http://www.xbrl.org/2003/instance}context"):
        parts = {name(e): (e.text or "").strip() for e in c.iter() if isinstance(e.tag, str)}
        if "explicitMember" not in parts and "startDate" in parts:  # group totals only
            periods[c.get("id")] = (parts["startDate"], parts["endDate"])
    return [{"start": periods[e.get("contextRef")][0], "end": periods[e.get("contextRef")][1],
             "val": float(e.text), "filed": filed, "form": "20-F"}
            for e in root.iter() if isinstance(e.tag, str) and name(e) == tag and e.text
            and e.get("contextRef") in periods and "TWD" in e.get("unitRef", "").upper()]


def fetch_annual():
    parts = []
    for name, (cik, role) in COMPANIES.items():
        r = http("GET", f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json").json()
        if name == "TSMC":
            add_new_filings(cik, r["facts"]["ifrs-full"])
        if role != "Customer":  # TEMP
            for tag, f in r["facts"]["us-gaap"].items():
                if ("InterestExpense" in tag or "InterestAndDebt" in tag or tag.startswith("IncomeTaxExpenseBenefit") or "Nonoperating" in tag or "NonOperating" in tag or "EquityMethodInvestments" in tag):
                    for u in f["units"]:
                        try:
                            v = yearly(r["facts"]["us-gaap"], [tag], u)
                            v = v[v.index >= 2015]
                            if len(v) > 2:
                                print("   TAG", name, tag, u, {int(k): round(x) for k, x in v.items()})
                        except Exception:
                            pass
        parts.append(company_rows(name, role, r["facts"]))
        time.sleep(0.5)
    return pd.concat(parts, ignore_index=True).round(1)


# ---------- ASML quarters ----------

def number(text):
    text = text.replace(",", "").replace("€", "").strip()
    return float(text) if re.fullmatch(r"\d+(\.\d+)?", text) else None


def read_release(page):
    """{'Q3 2025': {'net_sales': 7516, ...}, 'FY 2025': {...}} from the summary table of a release."""
    tree = html.fromstring(page)
    for sup in tree.xpath("//sup"):
        sup.drop_tree()
    out = {}
    for table in tree.xpath("//table[not(.//table)]"):
        heads = []
        for tr in table.xpath(".//tr"):
            cells = [" ".join(td.text_content().split()) for td in tr.xpath("./td|./th")]
            cells = [c for c in cells if c]
            found = [" ".join(c.split()) for c in cells if re.fullmatch(r"(Q[1-4]|FY) ?\d{4}", c)]
            if found:
                heads = [re.sub(r"(Q\d|FY) ?", r"\1 ", h) for h in found]
                continue
            if not heads or len(cells) < 2:
                continue
            label = re.sub(r"[\d.…()]+", " ", cells[0].lower())
            label = " ".join(label.replace("of which", " ").split())
            column = ROWS.get(label)
            values = [v for v in map(number, cells[1:]) if v is not None]
            if not column or not values:
                continue
            years = [h for h in heads if h.startswith("FY")]
            if len(values) > len(heads):  # a footnote number stands in its own cell
                values = [v for v in values if v >= 10]
            target = heads if len(values) == len(heads) else years if len(values) == len(years) else []
            for head, v in zip(target, values):
                out.setdefault(head, {}).setdefault(column, v)
        if any("net_sales" in v for v in out.values()):
            break
    return out


def euv_bookings(page):
    """EUV orders of the newest quarter, EUR millions, from the text. Older releases do not give them."""
    text = " ".join(html.fromstring(page).text_content().split()).replace("EU V", "EUV")
    m = re.search(r"net bookings[^€]{0,40}€ ?[\d.,]+ [bm]illion[ ,\d]{0,4} ?of which "
                  r"€ ?([\d.,]+) (b|m)illion[^.€]{0,20}EUV", text, re.I)
    return float(m[1].replace(",", "")) * (1000 if m[2].lower() == "b" else 1) if m else None


def release_pages(since):
    """The press release pages that ASML filed after a date."""
    sub = http("GET", f"https://data.sec.gov/submissions/CIK{ASML:010d}.json").json()
    lists = [sub["filings"]["recent"]]
    for f in sub["filings"]["files"]:
        if f["filingTo"] >= str(since.date()):
            lists.append(http("GET", f"https://data.sec.gov/submissions/{f['name']}").json())
    df = pd.concat([pd.DataFrame(x)[["form", "filingDate", "accessionNumber"]] for x in lists])
    d = pd.to_datetime(df["filingDate"])
    df = df[(df["form"] == "6-K") & (d > since) & d.dt.month.isin([1, 4, 7, 10]) & (d.dt.day >= 10)]
    for date, acc in sorted(zip(df["filingDate"], df["accessionNumber"])):
        base = f"https://www.sec.gov/Archives/edgar/data/{ASML}/{acc.replace('-', '')}"
        files = http("GET", f"{base}/index.json").json()["directory"]["item"]
        time.sleep(0.2)
        for f in files:
            name = f["name"].lower()
            if not name.endswith((".htm", ".html")) or "index" in name or re.fullmatch(r"r\d+\.htm", name):
                continue
            if int(f.get("size") or 0) > 1_500_000:
                continue
            page = http("GET", f"{base}/{f['name']}").content
            time.sleep(0.2)
            if b"nstalled Base" in page:
                yield date, f["name"], page


def fetch_quarters(old):
    """Old quarters are kept; only new releases are read."""
    complete = len(old) and old["quarter_end"].min() == FIRST_QUARTER
    old = old if complete else pd.DataFrame()
    since = old["quarter_end"].max() if complete else FIRST_QUARTER
    data = {}
    for date, name, page in release_pages(since):
        release = read_release(page)
        if not release:
            print(f"ASML release {date} {name}: no summary table")
            continue
        for head, values in release.items():
            kind, year = head.split()
            end = pd.Timestamp(int(year), 12 if kind == "FY" else int(kind[1]) * 3, 1) + pd.offsets.MonthEnd(0)
            values = {"backlog": values["backlog"]} if kind == "FY" and "backlog" in values else \
                {} if kind == "FY" else {k: v for k, v in values.items() if k != "backlog"}
            data.setdefault(end, {}).update(values)
        euv = euv_bookings(page)
        latest = max((h for h in release if h[0] == "Q"), key=lambda h: (h[-4:], h[1]), default=None)
        if euv and latest:
            end = pd.Timestamp(int(latest[-4:]), int(latest[1]) * 3, 1) + pd.offsets.MonthEnd(0)
            data[end]["euv_bookings"] = euv
        print(f"ASML release {date} {name}: {sorted(release)} EUV={euv}")
    columns = ["net_sales", "installed_base_sales", "system_sales", "net_bookings", "euv_bookings", "backlog",
               "gross_profit", "net_income"]
    new = pd.DataFrame.from_dict(data, orient="index").reindex(columns=columns)
    new["system_sales"] = new["net_sales"] - new["installed_base_sales"]
    new = new[(new.index >= FIRST_QUARTER)].rename_axis("quarter_end").reset_index()
    t = pd.concat([old, new[new["net_sales"].notna()]]) if len(old) else new[new["net_sales"].notna()]
    return t.drop_duplicates("quarter_end", keep="last").sort_values("quarter_end").reset_index(drop=True)


def check_quarters(t, annual, today):
    ends = pd.date_range(t["quarter_end"].min(), t["quarter_end"].max(), freq="QE")
    if list(ends) != list(t["quarter_end"]):
        raise ValueError(f"Quarters missing: {[str(d.date()) for d in ends.difference(t['quarter_end'])]}")
    if ends[0] != FIRST_QUARTER:
        raise ValueError(f"History starts late, at {ends[0].date()}")
    if (today - ends[-1]).days > 125:
        raise ValueError(f"Stale, last quarter is {ends[-1].date()}")
    if t[["net_sales", "installed_base_sales", "gross_profit", "net_income"]].isna().any().any():
        raise ValueError("A quarter has no sales, gross profit or net income")
    if t.loc[t["quarter_end"] <= "2025-12-31", "net_bookings"].isna().any():
        raise ValueError("Net bookings missing before 2026")
    year = t.groupby(t["quarter_end"].dt.year).agg(n=("net_sales", "size"), sales=("net_sales", "sum"),
                                                   profit=("net_income", "sum"))
    a = annual[annual["company"] == "ASML"].set_index("financial_year")
    for y, r in year[year["n"] == 4].iterrows():  # four quarters must add up to the annual report
        if y in a.index and (abs(r["sales"] / a.loc[y, "revenue"] - 1) > .005
                             or abs(r["profit"] / a.loc[y, "net_income"] - 1) > .01):
            raise ValueError(f"{y}: quarters give {r['sales']:.0f}/{r['profit']:.0f}, annual report "
                             f"{a.loc[y, 'revenue']:.0f}/{a.loc[y, 'net_income']:.0f}")


def main(today=None):
    today = today or pd.Timestamp.now()
    failed = 0
    path = OUT / "fact_annual.csv"
    try:
        annual = fetch_annual()
        if path.exists() and len(annual) < len(pd.read_csv(path)):
            raise ValueError("Fewer rows than before")
        write_csv(annual, path)
        print(f"ASML years     OK  rows={len(annual)}\n{annual.to_string()}")
    except Exception as e:
        print("ASML years     FAILED ", type(e).__name__, str(e)[:2000])
        failed = 1
    path = OUT / "fact_quarter.csv"
    try:
        annual = pd.read_csv(OUT / "fact_annual.csv")
        old = pd.read_csv(path, parse_dates=["quarter_end"]) if path.exists() else pd.DataFrame()
        t = fetch_quarters(old)
        print(t.to_string())
        check_quarters(t, annual, today)
        write_csv(t, path)
        print(f"ASML quarters  OK  rows={len(t)} latest={t['quarter_end'].max().date()}")
    except Exception as e:
        print("ASML quarters  FAILED ", type(e).__name__, str(e)[:2000])
        failed = 1
    return failed


if __name__ == "__main__":
    sys.exit(main())
