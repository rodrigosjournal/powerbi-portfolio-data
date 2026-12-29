"""Reads the text of a Form 8-K and decides what it really says. The code alone is not enough: companies also use
code 2.04 for a loan they pay back early by choice, and code 3.01 when they move to another stock exchange."""
import html
import re

HEADING = (r"(?i)notice of delisting or failure to satisfy a continued listing\s*(rule)?\s*(or)?\s*(standard)?s?;?"
           r"\s*(and)?\s*(transfer of listing)?\.?")
REASONS = {
    "price": r"minimum bid|bid price|minimum closing|average closing (share |sale )?price|less than \$1\.00|below \$1\.00",
    "size": r"(stockholders|shareholders).{0,3} equity|market value of|publicly held|market capitali",
    "late": r"5250\(c\)|timely fil|failure to file|did not (timely )?file|not (yet )?filed|delay(ed)? in filing|late filer",
    "board": r"audit committee|independent director|annual meeting|compensation committee",
    "move": r"voluntar(y|ily)[^.]{0,60}(withdraw|delist)|transfer (of )?(the |its )?(principal |primary )?"
            r"(listing|its|the)[^.]{0,80}(to|from)",
    "deal": r"merger|effective time|tender offer|redomicil|plan of arrangement|consummation",
    "bankruptcy": r"chapter 11|bankruptcy",
}
BROKEN = r"not in compliance|deficien|no longer (complies|meets|satisf)|did not (comply|meet)|below|failure to"
SOLVED = (r"regained compliance|(is|was) (now )?(back )?in (full )?compliance|matter (is|was) (now |therefore )*closed|has been cured"
          r"|has determined that the company complies")
RULES = {  # which rule is solved: the numbers of Nasdaq and the NYSE, or the words
    "price": r"bid price|5550\(a\)\(2\)|5450\(a\)\(1\)|802\.01c|average closing|minimum price",
    "size": r"equity|market value|mvls|publicly held|5550\(b\)|5450\(b\)|802\.01b|1003\(a\)|market capitali",
    "late": r"5250\(c\)|form 10-?.?[kq]|802\.01e|timely|periodic (financial )?report",
    "board": r"audit committee|independent director|5605|303a|5635|5640|annual meeting|public holders|voting rights|remediated the deficiency",
}
NOT_SURE = (r"\b(if|will|would|may|until|unless|could|once|should|when|in order to|in order for)\b|not (yet )?regained"
            r"|not in compliance|no assurance|believes?\b|await|neither|does not constitute|not received|request")
WARRANTS = (r"(?i)delist the company.{0,3}s? (?:public |publicly traded )?\W*warrants|commence proceedings to delist the "
            r"company’s (?:public )?warrants|value of its outstanding warrants")
DEFAULT = (r"(?i)notices? of (maturity |payment )?default|default notice|events? of default\W* (have |has |had |having )*(occurred|been)"
           r"|(is|are|was|were|being) in default|constitut\w+ an? (event of )?default|such non-payment is a default"
           r"|did not make (a|the|its|any|such|its)\b|failed to (make|pay|repay)|elected not to (make|pay)|forbear"
           r"|declared an event of default|demand\w* (for )?(immediate )?(re)?payment|maturity default|specified events? of default")
# "may" and not "May": the month is not a doubt
NOT_YET = r"\b(would|could|may|might|will|if|unless|until)\b[^,]{0,80}(constitut|[Dd]efault)|has not[^.]{0,80}[Dd]efault|\b[Nn]o ([Ee]vent of )?[Dd]efault"
TITLES = {"1.03": "bankruptcy or receivership", "1.05": "material cybersecurity incident", "2.04": "triggering events? that",
          "2.05": "costs associated with exit", "2.06": "material impairments", "3.01": "notice of delisting",
          "4.02": "non-?reliance on previously issued"}


def plain(page):
    """The text of an HTML page on one line."""
    page = re.sub(r"(?s)<(script|style|ix:header).*?</\1>", " ", page)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page))).strip()


def section(text, item, size=6000):
    """The part of the report under one item. Some reports first list all items, so an empty part is skipped."""
    parts = [text[m.start():m.start() + size] for m in re.finditer(r"(?i)item\s*" + item.replace(".", r"\s*\.\s*"), text)]
    if not parts:  # a wrong or missing number: look for the official title
        parts = [text[m.start():m.start() + size] for m in re.finditer("(?i)" + TITLES[item], text)]
    if not parts:
        return ""
    long = [p for p in parts if len(body(p)) >= 60]
    return (long or parts)[0]


def body(part):
    """The part without its heading, until the next item."""
    part = re.sub(HEADING, " ", part)
    part = re.sub(r"(?i)^\s*item\s*\d\s*\.\s*\d\d\.?", " ", part)
    return re.split(r"(?i)item\s*\d\s*\.\s*\d\d\s*\.?\s+[A-Z]", part)[0].strip()


def sentences_of(part):
    text = re.sub(r"\bMay (?=\d)", "month ", body(part))  # "May 4" is a date, not a doubt
    return [s.lower() for s in re.split(r"(?<=[a-z\)])\.\s+(?=[A-Z])", text)]


def solved_rules(part):
    """Which problems the exchange calls solved: [] if none, ['all'] if every rule is met."""
    done = [s for s in sentences_of(part) if re.search(SOLVED, s) and not re.search(NOT_SURE, s)]
    if not done:
        return []
    if any(re.search(r"all (of the |other |applicable |of )*(nasdaq |nyse american )*(llc )?(applicable )?(continued )?listing", s) for s in done):
        return ["all"]
    after = [s[re.search(SOLVED, s).start():] for s in done]  # "... regained compliance with the bid price rule"
    for texts in (after, done, [body(part).lower()]):
        rules = [k for k, v in RULES.items() if any(re.search(v, s) for s in texts)]
        if rules:
            return rules
    return ["all"]


def still_open(part, solved):
    """A letter can solve one problem and warn about another one."""
    for s in sentences_of(part):
        if re.search(SOLVED, s) or not re.search(r"not in compliance|no longer in compliance|out of compliance|"
                                                 r"determined to delist|does not comply|had been \$0\.10 or less", s):
            continue
        for k in ("price", "size"):
            if k not in solved and re.search(RULES[k], s):
                return k
    return ""


def listing_reason(part):
    """Why the stock exchange wrote to the company (item 3.01)."""
    if re.search(WARRANTS, part):
        return "warrants"  # only the warrants, not the shares
    solved = solved_rules(part)
    if solved:
        problem = still_open(part, solved) if solved != ["all"] else ""
        return (problem + ", " if problem else "") + "solved " + "+".join(solved)
    text = body(part).lower()
    if len(text) < 60:
        return "refers"
    if "believes that, as of the date of this filing" in text:
        return "other"
    found = {k: m.start() for k, v in REASONS.items() if (m := re.search(v, text))}
    if not found:
        return "other"
    if ("move" in found or "deal" in found) and not re.search(BROKEN, text):
        return "move" if "move" in found else "deal"
    serious = [k for k in found if k in ("price", "size", "late", "bankruptcy")]
    return min(serious or found, key=lambda k: found[k])


def debt(part, text):
    """Did the company default (item 2.04), or does it pay back early?"""
    part = part if len(body(part)) >= 200 else text  # "see item 1.01": read the whole report
    if re.search(r"(?i)notice of (full |conditional |partial |optional )*redemption", part):
        return "early"
    sentences = re.split(r"(?<=[a-z\)”])\.\s+(?=[A-Z])", part)
    return "default" if any(re.search(DEFAULT, s) and not re.search(NOT_YET, s) for s in sentences) else "other"


def label(item, text):
    """The label of one item of one report."""
    part = section(text, item)
    if not part:
        return "not in text"  # the company used a wrong code
    if item == "3.01":
        return listing_reason(part)
    if item == "2.04":
        return debt(part, text)
    return "yes"
