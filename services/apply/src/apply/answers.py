"""What to put in a question. Pure functions.

The order is: never answer, then what the profile says, then an answer you saved, then unknown.
Work authorization and demographics come only from what you set.
"""

import re
from dataclasses import dataclass

from apply.models import ApplyRequest
from apply.salary import salary


@dataclass(frozen=True)
class Question:
    label: str
    kind: str  # text, textarea, select, combobox, radio, checkbox, checkboxes, yesno, file
    options: tuple[str, ...] = ()
    required: bool = False


@dataclass(frozen=True)
class Resolution:
    value: str | None = None
    source: str = ""  # profile, saved, setting or salary
    never: bool = False  # left for you on purpose
    note: str = ""


def normalize(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def _has(label: str, pattern: str) -> bool:
    return re.search(pattern, label) is not None


# Ticking or signing any of these is a promise in your name.
CONSENT = (
    r"\b(i (certify|agree|acknowledge|consent|understand|authorize|accept|confirm|attest)|"
    r"consent|acknowledg\w*|certif(y|ication)|signature|electronic(ally)? sign\w*|e signature|"
    r"privacy (policy|notice)|terms (and|of)|arbitration|background check|marketing|"
    r"text messages?|sms|opt in)\b"
)
SCHOOL = (
    r"^(school|university|college)|(school|university) (name|are you)|"
    r"(which|what) (school|university)"
)
GRADUATION = r"graduation (date|month|year)|(expected|anticipated) graduation|when .*graduat"
LOCATION = r"^(what is your )?(current )?location|where are you (currently )?(located|based)"
PAY = r"salary|compensation|pay (expectation|requirement|rate)|hourly rate|desired pay"
DEMOGRAPHIC = (
    r"\b(gender|sex|race|racial|ethnic\w*|hispanic|latin[oax]|veteran|disabilit\w+|disabled|"
    r"lgbt\w*|sexual orientation|transgender|pronouns?)\b"
)


def _demographic(label: str, request: ApplyRequest) -> Resolution:
    mode = request.settings.demographics
    if mode == "blank" or _has(label, r"\bpronouns?\b"):
        return Resolution(never=True)
    if mode == "decline":
        return Resolution("Decline to answer", "setting")
    key = None
    if _has(label, r"\bgender\b|\bsex\b") and not _has(label, r"transgender|orientation"):
        key = "gender"
    elif _has(label, r"\brace\b|racial|ethnic"):
        key = "ethnicity"
    elif _has(label, r"\bveteran\b"):
        key = "veteran"
    elif _has(label, r"disabilit|disabled"):
        key = "disability"
    elif _has(label, r"\blgbt"):
        key = "lgbtq"
    value = request.profile.fields.get(key, "") if key else ""
    return Resolution(value, "profile") if value else Resolution()


def _authorization(label: str, request: ApplyRequest) -> Resolution | None:
    fields = request.profile.fields
    sponsor = fields.get("sponsorship", "")
    authorized_question = _has(
        label,
        r"(authori[sz]ed|eligible|legally (able|permitted|entitled)|right) to (legally )?work|"
        r"work authori[sz]ation",
    )
    if "sponsor" not in label and not authorized_question:
        return None
    if _has(label, r"\bnot (legally )?(authori[sz]ed|eligible)\b"):
        return Resolution()  # a negated question is too easy to answer backwards
    country = "US"
    if _has(label, r"\bcanada\b"):
        country = "Canada"
    elif _has(label, r"\bunited kingdom\b|\buk\b"):
        country = "UK"
    elif not _has(label, r"\bunited states\b|\bu s\b|\bus\b|\busa\b|in the country|this country"):
        named = re.search(r"\bto (?:legally )?work in (?:the )?([a-z]+)", label)
        if named and named.group(1) not in ("us", "united", "usa", "country", "location"):
            return Resolution()  # a country the profile says nothing about
    authorized = fields.get(f"authorized{country}", "")
    if _has(label, r"without (the )?(need (for|of) |requiring |any )?(visa |employer )?sponsor"):
        # "Can you work without sponsorship" is the two answers together.
        if not authorized or not sponsor:
            return Resolution()
        yes = authorized == "Yes" and sponsor == "No"
        return Resolution("Yes" if yes else "No", "profile")
    if "sponsor" in label:
        if country != "US":
            return Resolution()
        return Resolution(sponsor, "profile") if sponsor else Resolution()
    return Resolution(authorized, "profile") if authorized else Resolution()


MONTHS = (
    "January February March April May June July August September October November December"
).split()


def _month(date: str) -> str:
    return next((m for m in MONTHS if m[:3].lower() == date[:3].lower()), "")


def _year(date: str) -> str:
    found = re.search(r"(19|20)\d\d", date)
    return found[0] if found else ""


def _degree(text: str) -> str:
    """The level of a degree: "BS" and "Bachelor of Science" are both a bachelor."""
    for level, pattern in (
        ("bachelor", r"^(bachelor|b ?s|b ?a|b ?eng|bsc)\b"),
        ("master", r"^(master|m ?s|m ?a|m ?eng|msc|mba)\b"),
        ("associate", r"^associate"),
    ):
        if re.search(pattern, text):
            return level
    return ""


def _country(location: str) -> str:
    if re.search(r"\b(usa|u\.s\.a\.|united states)\b", location, re.IGNORECASE):
        return "United States"
    return ""


def _profile(question: Question, label: str, request: ApplyRequest) -> Resolution | None:
    """None means the profile has no rule for this question."""
    f = request.profile.fields
    school = next(iter(request.profile.education), {})
    job = next(iter(request.profile.experience), {})
    location = f.get("location", "")
    parts = [p.strip() for p in location.split(",")]
    full = " ".join(x for x in (f.get("firstName"), f.get("lastName")) if x)
    started, ends = school.get("start", ""), school.get("end", "")
    rules: list[tuple[str, str]] = [
        (r"^start date month", _month(started)),
        (r"^start date year", _year(started)),
        (r"^end date month", _month(ends)),
        (r"^end date year", _year(ends)),
        (r"^(legal )?first name|^given name", f.get("firstName", "")),
        (r"^(legal )?last name|^surname|^family name", f.get("lastName", "")),
        (r"preferred (first )?name|what .*(like|prefer) to be called", f.get("preferredName", "")),
        (r"^suffix", f.get("suffix", "")),
        (r"^(full |legal )?name$|^full name|^your name", full),
        (r"^e ?mail|email address", f.get("email", "")),
        (r"phone|mobile number", f.get("phone", "")),
        (r"linkedin", f.get("linkedin", "")),
        (r"git ?hub", f.get("github", "")),
        (r"website|portfolio|personal (site|url)|other (website|link)", f.get("website", "")),
        (r"date of birth|birth ?day", f.get("birthday", "")),
        (r"^(street )?address( line)?( 1)?$|^street", f.get("address", "")),
        (r"address( line)? 2", f.get("address2", "")),
        (r"address( line)? 3", f.get("address3", "")),
        (r"zip|postal code", f.get("postalCode", "")),
        (r"^city", parts[0] if len(parts) > 1 else ""),
        (r"^state( province)?$|^province", parts[1] if len(parts) > 2 else ""),
        (r"^country( of residence)?$", _country(location)),
        (LOCATION, location),
        (SCHOOL, school.get("school", "")),
        (r"^degree", school.get("degree", "")),
        (r"^(major|discipline|field of study)|your major", school.get("major", "")),
        (r"\bgpa\b|grade point", school.get("gpa", "")),
        (
            r"graduation (date|month|year)|(expected|anticipated) graduation|when .*graduat",
            school.get("end", ""),
        ),
        (r"^current (company|employer)", job.get("company", "")),
        (r"^current (title|position|role)", job.get("title", "")),
        (
            r"(earliest|available|preferred) start date|when can you start|date of availability",
            f.get("startDate", ""),
        ),
        (r"(latest )?end date|available until", f.get("endDate", "")),
        (r"relocat", f.get("relocate", "")),
    ]
    for pattern, value in rules:
        # Long questions are essays about a topic, not requests for that field.
        if _has(label, pattern) and len(label) < 90:
            return Resolution(value, "profile") if value else None
    return None


def resolve(question: Question, request: ApplyRequest) -> Resolution:
    label = normalize(question.label)
    settings = request.settings
    if _has(label, CONSENT):
        return Resolution(never=True)
    if _has(label, DEMOGRAPHIC):
        found = _demographic(label, request)
        if found.value is not None or found.never or settings.demographics != "mine":
            return found
        return _saved(label, request) or found
    authorization = _authorization(label, request)
    if authorization is not None:
        return authorization if authorization.value else _saved(label, request) or authorization
    if question.kind == "checkbox":
        return Resolution(never=True)  # a lone box is nearly always a promise
    if _has(label, r"how did you (hear|find|learn)|where did you (hear|find)|referral source"):
        if settings.heardFrom:
            return Resolution(settings.heardFrom, "setting")
        return _saved(label, request) or Resolution()
    if _has(label, r"(previously|ever) (been )?(employed|worked|work)|referred|former employee"):
        if settings.previousEmployee == "no" and question.kind != "text":
            return Resolution("No", "setting")
        return _saved(label, request) or Resolution()
    if _has(
        label, r"salary|compensation|pay (expectation|requirement|rate)|hourly rate|desired pay"
    ):
        return salary(label, request)
    profile = _profile(question, label, request)
    if profile is not None:
        return profile
    if question.kind == "textarea" and settings.essays == "leave":
        return Resolution()
    return _saved(label, request) or Resolution()


def _saved(label: str, request: ApplyRequest) -> Resolution | None:
    for item in request.answers:
        if normalize(item.question) == label and item.answer:
            return Resolution(item.answer, "saved")
    return None


def choose(value: str, options: tuple[str, ...] | list[str]) -> str | None:
    """The option that means this value, or None. It never settles for a near miss."""
    wanted = normalize(value)
    named = [(o, normalize(o)) for o in options]
    named = [(o, n) for o, n in named if n and not n.startswith("select")]
    for option, name in named:
        if name == wanted:
            return option

    def only(found: list[str]) -> str | None:
        return found[0] if len(found) == 1 else None

    declines = r"\b(decline|prefer not|(do not|don t|dont) (wish|want)|not (to )?(say|disclose))\b"
    if _has(wanted, declines):
        return only([o for o, n in named if _has(n, declines)])
    named = [(o, n) for o, n in named if not _has(n, declines)]
    if wanted == "yes":
        return only([o for o, n in named if n.startswith("yes") or n.startswith("i am a ")])
    if wanted == "no":
        return only(
            [o for o, n in named if n == "none" or n.startswith("no ") or n.startswith("i am not")]
        )
    if level := _degree(wanted):
        same = [o for o, n in named if _degree(n) == level]
        if same:
            return only(same)
    words = set(wanted.split())
    # "East Asian" is "Asian (Not Hispanic or Latino)": every word before the bracket is ours.
    heads = [(o, normalize(o.split("(")[0])) for o, _ in named]
    inside = [o for o, head in heads if head and set(head.split()) <= words]
    if inside:
        return only(inside)
    return only([o for o, n in named if n.startswith(wanted + " ")])
