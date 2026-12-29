"""Collects 12 months of Form 8-K reports of all companies on a US stock exchange, and marks the problems.

The SEC makes one big file every night with all companies and all reports, so every run starts from a complete list.
Only reports with a possible problem are opened, and only once: the result is kept in labels.csv.
After a change of filing_rules.py, delete labels.csv, so that all reports are read again."""
import json
import re
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from common import HEADERS, ROOT, http, write_csv
from filing_rules import label, plain

OUT = ROOT / "data" / "filings"
ZIP = Path("/tmp/submissions.zip")
BULK = "https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip"
REPORT = "https://www.sec.gov/Archives/edgar/data/{cik}/{folder}/{file}"
READ = ["1.03", "1.05", "2.04", "2.05", "2.06", "3.01", "4.02"]  # items that can be a problem, or a cost cut
LATE = ["NT 10-K", "NT 10-Q"]
PROBLEM = {("1.03", "yes"): 1, ("1.03", "company"): 1, ("1.03", "subsidiary"): 2, ("2.04", "default"): 3, ("3.01", "price"): 4,
           ("3.01", "size"): 4, ("3.01", "bankruptcy"): 4, ("4.02", "yes"): 5, ("2.06", "yes"): 6, ("3.01", "late"): 7,
           ("1.05", "yes"): 8, ("2.05", "yes"): 9}
LATE_REPORT, DELISTING, COST_CUTS = 7, 4, 9
KEEP_UPPER = {"AI", "US", "USA", "II", "III", "IV", "AMC", "QVC", "UWM", "CID", "NVIDIA", "AGCO", "UFP", "ATI", "ADT", "ITT",
              "UGI", "EOG", "AES", "AECOM", "IDEX", "IPG", "UMB", "OFG", "AXT", "EVI", "EZCORP"}
SMALL = {"OF", "THE", "AND", "FOR", "IN", "AT"}


def company_name(name, ticker):
    """SEC names are often in capitals and end with /DE/ or INC. The ticker makes each name unique."""
    short = re.sub(r"\s*[/\\]\s*[A-Za-z]{2,4}\s*[/\\]?\s*$", "", name).strip(" /\\")
    for _ in range(2):
        cut = re.sub(r"(?i),?\s+(inc\.?|corp\.?|corporation|co\.?|ltd\.?|limited|plc|n\.v\.|llc|l\.p\.|lp|company)$", "", short)
        short = short if cut.rstrip().endswith("&") else cut.strip(" ,.") or short  # keep "Deere & Co"
    if short.isupper():
        words = [w if w in KEEP_UPPER or not re.search("[AEIOUY]", w) else w.lower() if i and w in SMALL else
                 w.capitalize() if w.isalpha() else re.sub("[A-Z]{4,}", lambda m: m[0].capitalize(), w)
                 for i, w in enumerate(short.split())]
        short = " ".join(words).replace("'S", "'s").replace(".COM", ".com")
    return f"{short} ({ticker})"


def industry_of(sic, table):
    """Fama-French group of a SIC code."""
    if str(sic).isdigit():
        for row in table.itertuples():
            if row.sic_from <= int(sic) <= row.sic_to:
                return row.industry
    return "Other"


def kind_of(company):
    """'company' if it is on a US exchange and files annual reports of its own on Form 10-K."""
    forms = set(company["filings"]["recent"]["form"])
    if not [e for e in company["exchanges"] if e and re.search("(?i)nyse|nasdaq|cboe", e)]:
        return "not on an exchange"
    if forms & {"N-CSR", "NPORT-P", "N-CEN"}:
        return "fund"
    if company["sic"] == "6189" or company["sic"] in ("6199", "6221") and re.search(r"(?i)\b(etf|trust|fund)\b", company["name"]):
        return "fund"  # for example a fund that only holds Bitcoin or gold
    if company["sic"] == "6770" or re.search(r"(?i)\bacquisition\b", company["name"]):  # it only looks for a company to buy
        return "empty company"
    return "company" if forms & {"10-K", "10-Q"} else "foreign"


def reports_of(company, since):
    """8-K reports and late notices since a date."""
    r = company["filings"]["recent"]
    for i, form in enumerate(r["form"]):
        if r["filingDate"][i] >= since and (form == "8-K" or form in LATE):
            items = [x.strip() for x in r["items"][i].split(",") if x.strip()]
            yield form, r["filingDate"][i], items, r["accessionNumber"][i], r["primaryDocument"][i]


def news_of(form, items, no_cuts, names):
    """Plain words for a report without a problem: the two most important items."""
    if form in LATE:
        return "Late report"
    found = [n for n in names.itertuples() if n.item in items and not (n.item == "2.05" and no_cuts)]
    words = list(dict.fromkeys(n.news for n in found if n.item != "9.01"))
    return ", ".join(words[:2]) or "Attachment"


def find_problems(reports, labels):
    """One row per report and problem. A delisting risk ends when the exchange later says that this rule is met again."""
    m = labels.merge(reports[["report", "cik", "date"]], on="report")
    m["reason"] = m.label.str.split(", ").str[0]
    m["problem_no"] = [PROBLEM.get((i, x)) for i, x in zip(m["item"], m.reason)]
    solved = {}  # (company, reason): the last date on which it was solved
    for r in m[m.label.str.contains("solved ")].itertuples():
        for reason in r.label.split("solved ")[1].split("+"):
            solved[r.cik, reason] = max(solved.get((r.cik, reason), ""), r.date)
    ended = [no == DELISTING and why != "bankruptcy" and date < max(solved.get((cik, why), ""), solved.get((cik, "all"), ""))
             for no, why, cik, date in zip(m.problem_no, m.reason, m.cik, m.date)]
    late = reports.loc[reports.form.isin(LATE), ["report", "cik", "date"]].assign(problem_no=LATE_REPORT)
    out = pd.concat([m[m.problem_no.notna() & ~pd.Series(ended, index=m.index, dtype=bool)][["report", "cik", "date", "problem_no"]], late])
    return out.astype({"problem_no": int}).drop_duplicates().sort_values(["date", "report", "problem_no"], ignore_index=True)


def download(session):
    with session.get(BULK, stream=True, timeout=600) as r:
        r.raise_for_status()
        made = pd.Timestamp(r.headers["last-modified"]).tz_convert("Europe/Amsterdam").strftime("%Y-%m-%d %H:%M:%S")
        with open(ZIP, "wb") as f:
            for block in r.iter_content(1 << 22):
                f.write(block)
    return made


def collect(session):
    """All companies on an exchange and their reports."""
    tickers = session.get("https://www.sec.gov/files/company_tickers.json", timeout=60).json().values()
    industries = pd.read_csv(ROOT / "config" / "industries.csv")
    names = pd.read_csv(ROOT / "config" / "company_names.csv", dtype=str).set_index("cik").name.to_dict()
    companies, found, kinds, archive = [], [], {}, zipfile.ZipFile(ZIP)
    since = (pd.Timestamp.now(ZoneInfo("America/New_York")) - pd.DateOffset(months=12, days=7)).strftime("%Y-%m-%d")
    for cik in dict.fromkeys(int(t["cik_str"]) for t in tickers):
        try:
            c = json.loads(archive.read(f"CIK{cik:010d}.json"))
        except KeyError:
            continue
        kind = kind_of(c)
        kinds[kind] = kinds.get(kind, 0) + 1
        if kind != "company":
            continue
        ticker = c["tickers"][0]
        exchange = next(e for e in c["exchanges"] if e and re.search("(?i)nyse|nasdaq|cboe", e))
        name = f"{names[str(cik)]} ({ticker})" if str(cik) in names else company_name(c["name"], ticker)
        companies.append((cik, name, exchange, industry_of(c["sic"], industries)))
        found += [(cik, *r) for r in reports_of(c, since)]
    print(kinds)
    companies = pd.DataFrame(companies, columns=["cik", "company", "exchange", "industry"]).sort_values("cik")
    reports = pd.DataFrame(found, columns=["cik", "form", "date", "items", "report", "file"])
    first = (pd.Timestamp(reports.date.max()) - pd.DateOffset(months=12) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    return companies, reports[reports.date >= first].sort_values(["date", "report"], ignore_index=True)


def read_new(session, reports, labels):
    """Opens the reports that have no label yet."""
    known = set(zip(labels.report, labels["item"]))
    rows, failed = [], []
    for r in reports[reports.form == "8-K"].itertuples():
        todo = [i for i in READ if i in r.items and (r.report, i) not in known]
        if not todo:
            continue
        known.update((r.report, i) for i in todo)  # two companies can send one report together
        time.sleep(0.12)  # the SEC allows 10 requests per second
        try:
            page = plain(http("GET", REPORT.format(cik=r.cik, folder=r.report.replace("-", ""), file=r.file)).text)
        except (requests.RequestException, RuntimeError) as e:
            failed.append(f"{r.report}: {e}")
            continue
        rows += [(r.report, i, label(i, page)) for i in todo]
    print("reports opened", len({r[0] for r in rows}), "failed", len(failed), failed[:5])
    return pd.concat([labels, pd.DataFrame(rows, columns=labels.columns)], ignore_index=True), failed


def check(companies, reports, problems, old):
    today = pd.Timestamp.now(ZoneInfo("America/New_York")).tz_localize(None)
    if (today - pd.Timestamp(reports.date.max())).days > 5:
        raise ValueError(f"No new reports since {reports.date.max()}")
    if len(companies) < 3500 or len(reports) < 35000 or companies.company.duplicated().any():
        raise ValueError(f"Looks incomplete: {len(companies)} companies, {len(reports)} reports")
    if old and len(problems) < 0.8 * old:
        raise ValueError(f"Only {len(problems)} problems, previously {old}")
    if not set(problems.problem_no) >= {DELISTING, 5, LATE_REPORT, COST_CUTS}:  # these come in every week
        raise ValueError("A kind of problem is missing")


def save(companies, reports, problems, labels, made):
    names = pd.read_csv(ROOT / "config" / "form8k_items.csv", dtype=str)
    words = pd.read_csv(ROOT / "config" / "problems.csv").set_index("problem_no").news.to_dict()
    real = problems[problems.problem_no < COST_CUTS].groupby("report").problem_no.apply(lambda x: ", ".join(words[i] for i in sorted(x)))
    cuts = set(problems[problems.problem_no == COST_CUTS].report)
    out = reports.assign(news=[real.get(r.report) or news_of(r.form, r.items, r.report not in cuts, names) for r in reports.itertuples()],
                         problem=reports.report.isin(real.index).astype(int))
    again = out.groupby(["cik", "date", "news"]).cumcount()  # the same news twice on one day: number the second one
    out["news"] = [n if k == 0 else f"{n} ({k + 1})" for n, k in zip(out.news, again)]
    files, keep = [], set()
    for kind, table, cols in (("reports", out, ["report", "cik", "date", "news", "problem", "file"]),
                              ("problems", problems, ["report", "cik", "date", "problem_no"])):
        for month, part in table.groupby(table.date.str[:7]):
            name = f"{kind}_{month}.csv"
            write_csv(part[cols], OUT / name)
            files.append((kind, name, len(part)))
            keep.add(name)
    for f in [*OUT.glob("reports_*.csv"), *OUT.glob("problems_*.csv")]:
        if f.name not in keep:
            f.unlink()
    write_csv(pd.DataFrame(files, columns=["kind", "file", "rows"]), OUT / "files.csv")
    write_csv(companies, OUT / "companies.csv")
    write_csv(labels[labels.report.isin(reports.report)].sort_values(["report", "item"]), OUT / "labels.csv")
    now = datetime.now(ZoneInfo("Europe/Amsterdam")).strftime("%Y-%m-%d %H:%M:%S")
    write_csv(pd.DataFrame([("filings", now, made, reports.date.min(), reports.date.max())],
                           columns=["table", "updated_dutch_time", "sec_file_dutch_time", "first_day", "last_day"]), OUT / "updated.csv")


def corrected(labels):
    """Corrections made by hand after reading the report win from the rules."""
    fix = pd.read_csv(ROOT / "config" / "filing_corrections.csv", dtype=str).set_index(["report", "item"]).label
    return labels.assign(label=[fix.get((r, i), x) for r, i, x in zip(labels.report, labels["item"], labels.label)])


if __name__ == "__main__":
    session = requests.Session()
    session.headers.update(HEADERS)
    made = download(session)
    companies, reports = collect(session)
    path = OUT / "labels.csv"
    labels = pd.read_csv(path, dtype=str) if path.exists() else pd.DataFrame(columns=["report", "item", "label"])
    labels, failed = read_new(session, reports, labels)
    problems = find_problems(reports, corrected(labels))
    old = sum(len(pd.read_csv(f)) for f in OUT.glob("problems_*.csv"))
    check(companies, reports, problems, old)
    save(companies, reports, problems, labels, made)
    print(len(companies), "companies", len(reports), "reports", problems.problem_no.value_counts().sort_index().to_dict())
    if len(failed) > 20:
        sys.exit("Too many reports could not be opened")
