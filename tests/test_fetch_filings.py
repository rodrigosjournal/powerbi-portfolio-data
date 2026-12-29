import pandas as pd
import pytest

import fetch_filings as f
from filing_rules import label, plain, section, solved_rules

INDUSTRIES = pd.read_csv(f.ROOT / "config" / "industries.csv")
NAMES = pd.read_csv(f.ROOT / "config" / "form8k_items.csv", dtype=str)
HEAD = "Item 3.01 Notice of Delisting or Failure to Satisfy a Continued Listing Rule or Standard; Transfer of Listing. "


@pytest.mark.parametrize("item, text, expected", [
    ("3.01", HEAD + "On May 1 the Company received a letter from Nasdaq because the minimum bid price of its shares was below $1.00 for 30 days.", "price"),
    ("3.01", HEAD + "On May 1 the Company was told that it is not in compliance because its stockholders’ equity is less than $2.5 million.", "size"),
    ("3.01", HEAD + "The Company received a notice under Listing Rule 5250(c)(1) because it did not timely file its Form 10-Q with the SEC.", "late"),
    ("3.01", HEAD + "On May 1 the Company received a letter which says that it has regained compliance with the minimum bid price rule. The matter is closed.", "solved price"),
    ("3.01", HEAD + "The Company has regained compliance with the shareholder approval requirements in Rule 5635(a). Separately, the Company is not in compliance with the minimum bid price requirement in Rule 5550(a)(2).", "price, solved board"),
    ("3.01", HEAD + "The Company believes it has regained compliance with the stockholders’ equity requirement of at least $2.5 million.", "size"),
    ("4.02", "Item 5.02 Non-Reliance on Previously Issued Financial Statements. The 2025 results should no longer be relied upon by investors.", "yes"),
    ("3.01", HEAD + "The Company has 180 days for its bid price. If the Company has regained compliance by then, the matter will be closed.", "price"),
    ("3.01", HEAD + "The Company will voluntarily withdraw the listing from the New York Stock Exchange and transfer its listing to Nasdaq.", "move"),
    ("3.01", HEAD + "In connection with the Merger, at the Effective Time all shares were converted, and trading stopped before the market opened.", "deal"),
    ("2.04", "Item 2.04 Triggering Events. On May 1 the Company issued a conditional notice of redemption to redeem all of its 4.250% Senior Notes due 2027. An event of default did not occur in this case.", "early"),
    ("2.04", "Item 2.04 Triggering Events. On May 1 the Company received a notice of default from its bank, because it did not make a payment.", "default"),
    ("2.04", "Item 1.01 The bank signed a Forbearance Agreement after the default. Item 2.04 Triggering Events. See Item 1.01 of this report.", "default"),
    ("2.04", "Item 2.04 Triggering Events. " + "The holders can sell their notes to the Company, because its shares left the exchange. " * 3 + "It may ask for protection if a default occurs.", "other"),
    ("1.03", "Item 5.02 A new director joined the board.", "not in text"),
    ("1.03", "Item 1.03 Bankruptcy or Receivership. On May 1 the Company filed a petition under Chapter 11.", "yes"),
])
def test_label(item, text, expected):
    assert label(item, text) == expected


def test_section_skips_a_list_of_items_at_the_top():
    text = "Item 2.05 Costs. Item 9.01 Exhibits. Item 2.05 Costs. The Company will close two offices and 100 people will leave the Company this year. Item 9.01 Exhibits."
    assert "two offices" in section(text, "2.05")


def test_plain_and_solved():
    assert plain("<p>A&amp;B</p><script>x</script>\n <b>C</b>") == "A&B C"
    assert not solved_rules(HEAD + "The Company will be told when it is in compliance. No assurance can be given.")


@pytest.mark.parametrize("name, expected", [
    ("GoPro, Inc.", "GoPro (X)"), ("DEERE & CO", "Deere & Co (X)"), ("8X8 INC /DE/", "8X8 (X)"), ("AMETEK INC/", "Ametek (X)"),
    ("TILLY'S, INC.", "Tilly's (X)"), ("JACK IN THE BOX INC /NEW/", "Jack in the Box (X)"), ("CSX CORP", "CSX (X)"),
])
def test_company_name(name, expected):
    assert f.company_name(name, "X") == expected


def test_industry():
    assert f.industry_of("2834", INDUSTRIES) == "Medicines and biotech"
    assert f.industry_of("7372", INDUSTRIES) == "Software"
    assert f.industry_of("", INDUSTRIES) == "Other"
    assert INDUSTRIES.industry.nunique() == 49


def test_kind():
    c = {"name": "A", "exchanges": ["Nasdaq"], "sic": "2834", "filings": {"recent": {"form": ["10-K"]}}}
    assert f.kind_of(c) == "company"
    assert f.kind_of({**c, "exchanges": [None, "OTC"]}) == "not on an exchange"
    assert f.kind_of({**c, "sic": "6221", "name": "Some Bitcoin ETF"}) == "fund"
    assert f.kind_of({**c, "sic": "6770"}) == "empty company"
    assert f.kind_of({**c, "filings": {"recent": {"form": ["20-F"]}}}) == "foreign"


def test_news():
    assert f.news_of("8-K", ["9.01", "5.02", "2.02"], True, NAMES) == "Directors or managers, Results"
    assert f.news_of("8-K", ["2.05", "9.01"], False, NAMES) == "Cost cuts"
    assert f.news_of("8-K", ["2.05", "9.01"], True, NAMES) == "Attachment"
    assert f.news_of("NT 10-Q", [], True, NAMES) == "Late report"


def test_problems_and_solved_delisting():
    reports = pd.DataFrame([("a", 1, "2026-01-01", "8-K"), ("b", 1, "2026-02-01", "8-K"), ("c", 2, "2026-01-01", "8-K"),
                            ("d", 2, "2026-03-01", "NT 10-K")], columns=["report", "cik", "date", "form"])
    labels = pd.DataFrame([("a", "3.01", "price"), ("b", "3.01", "solved price"), ("c", "3.01", "size"), ("c", "2.04", "early")],
                          columns=["report", "item", "label"])
    p = f.find_problems(reports, labels)
    assert p[["report", "problem_no"]].values.tolist() == [["c", 4], ["d", 7]]  # company 1 solved its problem
    again = pd.concat([labels, pd.DataFrame([("d2", "3.01", "price")], columns=labels.columns)])
    r2 = pd.concat([reports, pd.DataFrame([("d2", 1, "2026-04-01", "8-K")], columns=reports.columns)])
    assert 1 in f.find_problems(r2, again).cik.values  # a new warning after that counts again
    other = labels.replace("solved price", "solved size")
    assert 1 in f.find_problems(reports, other).cik.values  # another problem was solved, not this one


def test_check():
    companies = pd.DataFrame({"company": [str(i) for i in range(4000)]})
    today = pd.Timestamp.now().strftime("%Y-%m-%d")
    reports = pd.DataFrame({"date": [today] * 40000})
    problems = pd.DataFrame({"problem_no": list(range(1, 10)) * 9})
    f.check(companies, reports, problems, 80)
    with pytest.raises(ValueError, match="Only"):
        f.check(companies, reports, problems, 200)
    with pytest.raises(ValueError, match="No new"):
        f.check(companies, reports.assign(date="2020-01-01"), problems, 0)
    with pytest.raises(ValueError, match="incomplete"):
        f.check(companies.head(10), reports, problems, 0)
