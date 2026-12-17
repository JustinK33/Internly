"""Eligibility rules, ported from `Rules` and `String.plain` in Sources/Internly/Scanner.swift.

Pure functions, no I/O. Behavior is pinned to the Swift version by tests/fixtures/rules_golden.json.
Swift matched with ICU regexes, case-insensitively. These are the same patterns on `re`.
"""

import re
from datetime import datetime

# Swift's CharacterSet.newlines. Splitting on each one (so "\r\n" yields an empty line between)
# keeps line indexes identical to Swift's components(separatedBy: .newlines).
_NEWLINES = re.compile("[\n\r\u000b\u000c\u0085\u2028\u2029]")


def has(pattern: str, text: str) -> bool:
    return re.search(pattern, text, re.IGNORECASE) is not None


def matches(pattern: str, text: str) -> list[str]:
    return [m.group(0) for m in re.finditer(pattern, text, re.IGNORECASE)]


def _lines(text: str) -> list[str]:
    return _NEWLINES.split(text)


_EXCLUDED_TITLE = (
    r"\b(android|ios|mobile|embedded|firmware|hardware|postdoc|sales|marketing|mba|"
    r"product manager|ph\.?d|masters only)\b"
)

_CATEGORIES = [
    ("Quantitative", r"quant(itative)? (developer|engineer|research|trading|trader)"),
    ("Data science", "data scien"),
    ("Data engineering", "data (engineer|infrastructure|platform)"),
    ("AI & ML", r"\b(ai\b|ml\b|artificial intelligence|machine learning|applied scien)"),
    ("Cloud", "cloud"),
    ("DevOps", r"devops|site reliability|\bsre\b|infrastructure engineer"),
    ("Security", "security engineer|cybersecurity"),
    ("Platform", "platform engineer"),
    ("Product", "product engineer"),
    ("Software", r"software|developer|back[ -]?end|front[ -]?end|full[ -]?stack|\bswe\b"),
]


def wanted(title: str, extra: str) -> bool:
    """A title the boards would keep, or an internship title that matches `extra` and is not one
    of the excluded kinds (mobile, embedded, hardware, sales, ...)."""
    if category(title) is not None:
        return True
    return (
        has(r"\b(intern(ship|s)?|co[ -]?op)\b", title)
        and not has(_EXCLUDED_TITLE, title)
        and has(extra, title)
    )


def category(title: str) -> str | None:
    if not has(r"\b(intern(ship|s)?|co[ -]?op)\b", title) or has(_EXCLUDED_TITLE, title):
        return None
    for name, pattern in _CATEGORIES:
        if has(pattern, title):
            return name
    return None


_TERM = (
    r"\b(?:(?:winter|spring|summer|fall|autumn)[\s,/\u2013-]+20\d\d|"
    r"20\d\d[\s,/\u2013-]+(?:winter|spring|summer|fall|autumn))\b"
)
_SEASON_MONTH = {"Winter": 1, "Spring": 3, "Summer": 6, "Fall": 9, "Autumn": 9}


def term(text: str, now: datetime) -> str | None:
    """The first future session (2027 or later) named in the text, like "Summer 2027"."""
    tz = now.astimezone().tzinfo
    for i, line in enumerate(_lines(text)):
        if not has(_TERM, line):
            continue
        if i > 0 and has(
            r"graduat|class of|return(?:ing)? to (school|university)|degree (?:by|in)", line
        ):
            continue
        for match in matches(_TERM, line):
            years = matches(r"20\d\d", match)
            seasons = matches("[a-z]+", match)
            if not years or not seasons or int(years[0]) < 2027:
                continue
            year, season = int(years[0]), seasons[0].capitalize()
            start = datetime(year, _SEASON_MONTH.get(season, 1), 1, tzinfo=tz)
            if start > now:
                return f"{season} {year}"
        if i == 0:
            return None
    return None


_PAY = (
    r"\$\s?[\d,.]+k?(?:\s*(?:-|\u2013|\u2014|to)\s*\$?\s?[\d,.]+k?)?\s*"
    r"(?:(?:/|per |an? )\s*)?"
    r"(?:hours?|hrs?|h\b|hourly|months?|mo\b|weeks?|year|yr|annual(?:ly)?)"
)
_HOURLY = (
    r"\bhourly\b[^$\d.]{0,80}"
    r"(\$\s*\d{1,3}(?:\.\d{1,2})?(?:\s*(?:-|\u2013|to)\s*\$?\s*\d{1,3}(?:\.\d{1,2})?)?)"
    r"(?![\d,.]|\s*(?:/|per))"
)
_MONTHLY = r"\bmonthly (?:base )?(?:salary|pay|rate)\b[^$\d.]{0,40}(\$[\d,]+(?:\.\d+)?)"


def _amount(token: str) -> float | None:
    lowered = token.lower()
    try:
        number = float(lowered.replace(",", "").replace("k", ""))
    except ValueError:
        return None
    return number * 1000 if lowered.endswith("k") else number


def salary(raw: str) -> str | None:
    """The first pay figure worth at least $17/hour, or a note that pay is undisclosed."""
    if has(r"\bunpaid\b|volunteer only", raw):
        return None
    flags = re.IGNORECASE
    normalized = re.sub(_MONTHLY, r"\1/month", raw, flags=flags)
    normalized = re.sub(re.escape(" USD per "), " per ", normalized, flags=flags)
    normalized = re.sub(_HOURLY, r"\1/hr", normalized, flags=flags)
    for found in matches(_PAY, normalized):
        amounts = [a for a in map(_amount, matches(r"\d[\d,.]*k?", found)) if a is not None]
        if has("month|mo$", found):
            factor = 2080 / 12
        elif has("week", found):
            factor = 40.0
        elif has("year|yr|annual", found):
            factor = 2080.0
        else:
            factor = 1.0
        if (max(amounts) if amounts else 0) / factor >= 17:
            return found
    if has(_PAY, normalized):
        return None
    if has(
        r"\bpaid (summer |full.time )?(internship|co.op|position|role)|"
        r"interns (are|will be) paid|competitive (salary|pay)|paid hourly",
        raw,
    ):
        return "Paid - amount undisclosed"
    return None


def undergraduate(text: str) -> bool:
    if not has(r"undergrad|bachelor|\bb\.?s\.?\b", text) or has(
        r"(ph\.?d|master.?s|graduate students?) only|"
        r"must (?:be )?(?:pursuing|enrolled in) (?:a )?(?:master|phd)",
        text,
    ):
        return False
    graduation = " ".join(
        line for line in _lines(text) if has(r"graduat(ing|ion|e (in|between|by))", line)
    )
    years = [int(y) for y in matches(r"\b20\d\d\b", graduation)]
    if len(years) == 1 and years[0] < 2028 and has("or later|or after", graduation):
        return True
    if years and not min(years) <= 2028 <= max(years):
        return False
    return not has(r"(?:december|fall|august) 2028 (?:or later|through|to)", graduation)


_US = (
    r"\b(united states|usa|us|u\.s\.a?|nyc|sf|new york|san francisco|seattle|boston|chicago|austin|"
    r"palo alto|mountain view)\b|,\s*(AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|"
    r"MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|"
    r"DC)\b"
)


def us(location: str) -> bool:
    return not has(
        r"canada|india\b|united kingdom|london|australia|germany|ireland|toronto", location
    ) and has(_US, location)


def plain(html: str) -> str:
    """HTML to text. Unescapes angle brackets first so escaped markup is stripped too."""
    text = html.replace("&lt;", "<").replace("&gt;", ">")
    text = re.sub(r"</(p|li|div)>|<br\s*/?>", "\n", text)
    text = re.sub(r"<[^>]*>", " ", text)
    for entity, char in (
        ("&amp;", "&"),
        ("&nbsp;", " "),
        ("&#39;", "'"),
        ("&ndash;", "\u2013"),
        ("&mdash;", "\u2013"),
        ("&quot;", '"'),
    ):
        text = text.replace(entity, char)
    return re.sub(r"[ \t]+", " ", text).strip()
