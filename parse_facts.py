"""Read booking facts out of what someone said (DECISIONS.md D37).

Dates, times and party sizes are parsed into values (2027-01-07, 20:00, 4) and compared as
values, not as phrase lists. Every parse says whether it is certain:
    "8 PM", "20:00", "tomorrow", "January 7th"       -> certain
    "8 o'clock", "at 8" (am or pm?), "next Thursday" -> uncertain: flag for the reviewer
Names are matched against the test's accepted spellings; phone numbers by their digits.

match_fact() returns "yes", "no" or "uncertain" ("uncertain" means: don't reject, flag it).
"""

import re
from datetime import date, timedelta

from restaurant import normalise_phone

YES, NO, UNCERTAIN = "yes", "no", "uncertain"

WORD_NUM = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve".split())}
NUM = r"(\d{1,2}|" + "|".join(WORD_NUM) + r")"
# Spelled-out minutes after a spelled or digit hour: "seven thirty p.m.", "eight fifteen" (D87).
MINUTE_WORDS = {"oh five": 5, "o five": 5, "ten": 10, "fifteen": 15, "twenty": 20,
                "twenty five": 25, "thirty": 30, "thirty five": 35, "forty": 40,
                "forty five": 45, "fifty": 50, "fifty five": 55}
MIN = r"(" + "|".join(sorted(MINUTE_WORDS, key=len, reverse=True)) + r")"
MONTHS = {m: i + 1 for i, m in enumerate(
    "january february march april may june july august september october november december".split())}
MONTH = r"(" + "|".join(list(MONTHS) + [m[:3] for m in MONTHS]) + r")\.?"
WEEKDAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
RELATIVE_DATE_WORDS = ["day after tomorrow", "tomorrow", "tonight", "today"]


def _num(s: str) -> int:
    return int(s) if s.isdigit() else WORD_NUM[s]


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().replace("\u2019", "'"))


# --- dates -------------------------------------------------------------------

def parse_dates(text: str, today: date) -> list[tuple[str, bool]]:
    """[(YYYY-MM-DD, certain), ...] for every date expression in the text."""
    t, out = _clean(text), []
    if re.search(r"\bday after tomorrow\b", t):
        out.append(((today + timedelta(days=2)).isoformat(), True))
        t = t.replace("day after tomorrow", " ")
    if re.search(r"\btomorrow\b", t):
        out.append(((today + timedelta(days=1)).isoformat(), True))
    if re.search(r"\b(today|tonight|this evening)\b", t):
        out.append((today.isoformat(), True))
    for m in re.finditer(r"\b(this |next |on )?(" + "|".join(WEEKDAYS) + r")\b", t):
        target = WEEKDAYS.index(m.group(2))
        ahead = (target - today.weekday()) % 7
        certain = ahead != 0 and (m.group(1) or "").strip() != "next"
        out.append(((today + timedelta(days=ahead or 7)).isoformat(), certain))
    for m in re.finditer(r"\b(\d{4})-(\d{2})-(\d{2})\b", t):
        out.append((f"{m.group(1)}-{m.group(2)}-{m.group(3)}", True))
    pats = [MONTH + r" (\d{1,2})(?:st|nd|rd|th)?(?:,? (\d{4}))?",
            r"(\d{1,2})(?:st|nd|rd|th)? (?:of )?" + MONTH + r"(?:,? (\d{4}))?"]
    for i, p in enumerate(pats):
        for m in re.finditer(r"\b" + p, t):
            g = m.groups()
            mon, day, year = (g[0], g[1], g[2]) if i == 0 else (g[1], g[0], g[2])
            month = MONTHS.get(mon) or next(v for k, v in MONTHS.items() if k.startswith(mon))
            y = int(year) if year else today.year
            try:
                d = date(y, month, int(day))
            except ValueError:
                continue
            if not year and d < today:
                d = date(y + 1, month, int(day))
            out.append((d.isoformat(), True))
    return out


def relative_date_words(text: str) -> list[str]:
    t, found = _clean(text), []
    for w in RELATIVE_DATE_WORDS:
        if re.search(r"\b" + w + r"\b", t):
            found.append(w)
            t = t.replace(w, " ")
    return found


# --- times -------------------------------------------------------------------

def parse_times(text: str) -> list[tuple[str, bool]]:
    """[(HH:MM, certain), ...]. An hour without am/pm gives both readings, uncertain."""
    t, out = _clean(text).replace("-", " "), []

    def add(h, mnt, ampm, certain=True):
        if ampm:
            h = h % 12 + (12 if ampm.startswith("p") else 0)
            out.append((f"{h:02d}:{mnt:02d}", certain))
        else:  # am or pm unknown
            for hh in sorted({h % 12, h % 12 + 12}):
                out.append((f"{hh:02d}:{mnt:02d}", False))

    # "seven thirty p.m.", "seven thirty in the evening" (certain); "seven thirty" (am or pm?)
    for m in re.finditer(r"\b" + NUM + r" " + MIN + r"\b(?:\s*(a\.?\s?m\b\.?|p\.?\s?m\b\.?|"
                         r"in the evening|at night|tonight|tomorrow night|tomorrow evening|"
                         r"in the afternoon|in the morning))?", t):
        h = _num(m.group(1))
        if h > 12:
            continue
        ampm = m.group(3)
        if ampm and not ampm.startswith(("a", "p")):
            ampm = "am" if "morning" in ampm else "pm"
        add(h, MINUTE_WORDS[m.group(2)], ampm)
    for m in re.finditer(r"\b" + NUM + r"(?::(\d{2}))?\s*(a\.?\s?m\b\.?|p\.?\s?m\b\.?)", t):
        add(_num(m.group(1)), int(m.group(2) or 0), m.group(3))
    for m in re.finditer(r"\b" + NUM + r"(?::(\d{2}))?(?: o'?clock)? (in the evening|at night|"
                         r"tonight|tomorrow night|tomorrow evening|in the afternoon|"
                         r"in the morning)", t):
        add(_num(m.group(1)), int(m.group(2) or 0), "am" if "morning" in m.group(3) else "pm")
    for m in re.finditer(r"\b" + NUM + r" o'?clock\b(?! (in the|at night|tonight|"
                         r"tomorrow night|tomorrow evening))", t):
        add(_num(m.group(1)), 0, None)
    for m in re.finditer(r"\b([01]?\d|2[0-3]):([0-5]\d)\b(?!\s*(a\.?\s?m|p\.?\s?m))", t):
        h, mnt = int(m.group(1)), int(m.group(2))
        if h >= 13 or h == 0:
            out.append((f"{h:02d}:{mnt:02d}", True))
        else:
            add(h, mnt, None)
    for m in re.finditer(r"\bat " + NUM + r"\b(?!(:\d| " + MIN + r"\b|\s*(a\.?\s?m|p\.?\s?m|o'?clock|people|"
                         r"persons|guests|in the|at night|tonight)))", t):
        add(_num(m.group(1)), 0, None)
    if re.search(r"\b(noon|midday)\b", t):
        out.append(("12:00", True))
    if re.search(r"\bmidnight\b", t):
        out.append(("00:00", True))
    return out


# --- party size, names, phones ---------------------------------------------------

def parse_people(text: str) -> list[tuple[int, bool]]:
    t, out = _clean(text), []
    not_time = r"(?!(:\d| " + MIN + r"\b|\s*(a\.?\s?m|p\.?\s?m|o'?clock)))"  # "table for 8 p.m." is a time
    for p in [r"\b(?:table|reservation|booking|book|reserve)(?: a table)? for " + NUM + r"\b" + not_time,
              r"\b" + NUM + r" (?:people|persons|guests|of us)\b",
              r"\bparty of " + NUM + r"\b"]:
        out += [(_num(m.group(1)), True) for m in re.finditer(p, t)]
    if not out:  # a bare "for four" (not a time)
        out += [(_num(m.group(1)), False) for m in re.finditer(
            r"\bfor " + NUM + r"\b" + not_time, t)]
    return out


def parse_names(text: str) -> list[str]:
    pats = [r"\b(?:I'm|I am|my name is|my name's|this is|name is|it's)\s+([A-Z][a-z]+)",
            r"\b([A-Z][a-z]+)\s+here\b"]
    t = text.replace("\u2019", "'")
    names = [m.group(1) for p in pats for m in re.finditer(p, t)]
    return [n for n in names if n.lower() not in {"calling", "looking", "here", "the"}]


def parse_phones(text: str) -> list[str]:
    """Phone-like numbers as 05XXXXXXXX-style digits (+966 5... becomes 05...)."""
    found = []
    text = re.sub(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}:\d{2}\b", " ", text)  # not dates/times
    for run in re.findall(r"\+?\d[\d\s\-().]*\d", text):
        digits = re.sub(r"\D", "", normalise_phone(run.strip()))
        if digits.startswith("966"):
            digits = "0" + digits[3:]
        if len(digits) >= 7:
            found.append(digits)
    return found


# --- matching ----------------------------------------------------------------------

def _word_in(text: str, word: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(word.lower()) + r"(?![a-z0-9])",
                     _clean(text)) is not None


def match_fact(key: str, text: str, fact: dict, today: date) -> str:
    """Does the text state this fact? "yes", "no" or "uncertain" (flag, don't reject)."""
    if key == "phone":
        return YES if fact["digits"] in parse_phones(text) else NO
    if key == "name":
        spellings = fact.get("accept") or [str(fact["value"])]
        return YES if any(_word_in(text, s) for s in spellings) else NO
    parse = {"date": lambda: parse_dates(text, today), "time": lambda: parse_times(text),
             "people": lambda: parse_people(text)}[key]
    found = parse()
    value = fact["value"]
    if any(v == value and c for v, c in found):
        return YES
    if any(v == value for v, _ in found):
        return UNCERTAIN
    return NO


def heard_value(key: str, text: str, today: date):
    """What value the text gives for this fact (for mismatch flags), or None."""
    if key == "phone":
        p = parse_phones(text)
        return max(p, key=len) if p else None
    if key == "name":
        n = parse_names(text)
        return n[0] if n else None
    found = {"date": lambda: parse_dates(text, today), "time": lambda: parse_times(text),
             "people": lambda: parse_people(text)}[key]()
    certain = [v for v, c in found if c]
    return certain[0] if certain else (found[0][0] if found else None)


def extract(key: str, text: str, today: date):
    """(value, certain) for this fact in a caller's line, or None."""
    if key == "phone":
        p = parse_phones(text)
        return (p[0], True) if p else None
    if key == "name":
        n = parse_names(text)
        return (n[0], True) if n else None
    found = {"date": lambda: parse_dates(text, today), "time": lambda: parse_times(text),
             "people": lambda: parse_people(text)}[key]()
    if not found:
        return None
    certain = [v for v, c in found if c]
    if certain:
        return certain[0], True
    if key == "time":  # both readings: prefer the one inside opening hours (1 PM - 1 AM)
        inside = [v for v, _ in found if v >= "13:00" or v < "01:00"]
        return (inside or [found[0][0]])[0], False
    return found[0][0], False
