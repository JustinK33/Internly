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
    # text, textarea, select, combobox, listbox, radio, checkbox, checkboxes, yesno, file or yours
    kind: str
    options: tuple[str, ...] = ()
    required: bool = False
    section: str = ""  # the legends and heading above it
    hint: str = ""  # its name, id and the classes around it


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
    r"\b(i (certify|agree|acknowledge|consent|understand|authorize|accept|confirm|declare|"
    r"have read|ve read|hereby)|undersigned|please (sign|initial)|sign (by typing|here|your name)|"
    r"to sign( below| here)?$|e ?sign(ature)?|initial here|applicant( s)? initials?|"
    r"(?<!middle )initials|"
    r"attest(s|ed|ation)?(?! (experience|engagements?|services?))|affirm(s|ed|ation)?|"
    r"consent|acknowledg\w*|certif(y|ication)|signature|electronic(ally)? sign\w*|e signature|"
    r"privacy (policy|notice)|terms (and|of)|arbitration|background check|marketing|"
    r"text messages?|sms|opt in)\b"
)
# The title of a block that ends in a signature. Nothing is typed into one. The word has to open or
# close the title in the way titles do: "Signature Aviation" is only a name.
_SIGNS = r"(e ?sign(ature)?|signature|attest(ation)?|certify|certification|acknowledg\w*)"
SIGNING = (
    rf"^{_SIGNS}($| (of|and|statement|section|required|by)\b)|"
    rf"\b{_SIGNS}( (statement|section|required|of (the )?applicant|and agreement))?$|"
    r"\bself identif\w*"
)
SIGNING_NAME = r"signature|\be ?sign\b|disability (signature|date)"
# Never remembered from a form, nor typed from what was remembered.
SENSITIVE = (
    r"\b(password|ssn|social security|date of birth|dob|birth ?(day|date)|"
    r"security (question|answer)|mother s maiden)\b"
)
CONTACT = r"^e ?mail|email address|phone|mobile number"
# A name as it is on your ID, middle name and all. A plain "full name" is first and last.
LEGAL_NAME = (
    r"^(your )?(full legal|legal full|legal) name($| (as|first)\b)|"
    r"^(your )?(full )?(legal )?name\b.*\bmiddle\b"
)
MIDDLE_NAME = r"^(legal )?middle (name|initial)"
# What a block about somebody else asks for, besides how to reach them.
NAME_OR_EMPLOYER = (
    r"^(legal )?(full |first |last )?name$|^full name|^your name|^(legal )?(first|last) name|"
    r"^current (company|employer|title|position|role)|"
    rf"{LEGAL_NAME}|{MIDDLE_NAME}"
)
# Whose email or phone it is, or which part of one. None of these is yours to give.
NOT_YOUR_CONTACT = (
    r"\b((?<!to )references?|referee|referr\w+|emergency|supervisor|manager|guardian|parents?|"
    r"recommender|professor|(ref|contact) \d+|(?<!no )(?<!without )extension|device|phone type|"
    r"country phone code)\b|^(phone )?(country|dialing) code"
)
# A block about somebody else.
OTHERS_SECTION = (
    r"^((professional|personal) )?references?( \d+| contacts?| information)?$|"
    r"\b(references|emergency|recommenders?)\b"
)
# Something to ask the employer for, which is not what your disability setting says.
_SETTING = r"(disabilit\w+|interview\w*|application)"
ACCOMMODATION = (
    r"\breasonable accommodat|\b(require|need|request)\w*\b.{0,40}\baccommodations?\b|"
    r"^accommodations?( request\w*| needs?)?$|"
    rf"\b{_SETTING}\b.{{0,60}}\b(accommodat\w*|adjustments?)\b|"
    rf"\b(accommodat\w*|adjustments?)\b.{{0,60}}\b{_SETTING}\b|"
    r"\bassistance (with|during|in|for|to complete) (the |your |this |an? )?(application|interview)"
)
# Whether you may be kept in mind for other jobs. Only this is yours to pre-answer, so a question
# that also asks for anything in MORE_THAN_THAT stays a promise.
OTHER_ROLES = (
    r"\bconsider(ed|ing)?\b.{0,40}\b(other|future|additional) (\w+ ){0,2}"
    r"(opportunit\w+|roles?|positions?|openings?|jobs?)\b"
)
MORE_THAN_THAT = (
    r"privacy|terms|arbitration|background|marketing|\bsms\b|text message|certif|signature|"
    r"acknowledg|third part|affiliat|partner|share"
)
GOVERNMENT = (
    r"\b(prior|previous|former)\b.{0,20}\bgovernment (employ\w*|service|experience)\b|"
    r"\b(work(ed|ing)?|employed|served)\b.{0,20}\b(for|in|by) (the |a )?"
    r"(u ?s |united states )?(federal )?government\b"
)
# The export control countries the profile asks about. A list naming any other is left alone.
EMBARGOED = r"\b(cuba|iran|north korea|syria)\b"
OTHER_EMBARGOED = r"\b(russia|belarus|china|venezuela|crimea|donetsk|luhansk|sudan|iraq)\b"
# Which kind of "yes, I may work here", when a form offers more than one.
US_STATUS = {
    "Citizen or permanent resident": r"citizen|permanent resident|green card",
    "Visa": r"\bvisa\b",
}
FOLLOW_UP = r"^if (you (answered|selected|chose) )?(yes|so|no|other)\b"
PLACEHOLDER = r"^(select|please (select|choose))\b|^choose( (one|an?)( \w+)?| option)?$|^no answer$"
SCHOOL = (
    r"^(school|university|college)|(school|university) (name|are you)|"
    r"(which|what) (school|university)"
)
GRADUATION = r"graduation (date|month|year)|(expected|anticipated) graduation|when .*graduat"
GPA = r"\bgpa\b|grade point"
# The months a season stands for, as forms offer graduation dates.
SEASONS = {
    "spring": (1, 6),
    "summer": (6, 8),
    "fall": (8, 12),
    "autumn": (8, 12),
    "winter": (12, 12),
}
LOCATION = r"^(what is your )?(current )?location|where are you (currently )?(located|based)"
WORK_HISTORY = r"\b(work|employment|professional) (experience|history)\b"
# Asked at length, with the office and the days spelled out.
AGREES = r"\b(comfortable|able|willing|open|available|can you)\b"
IN_OFFICE = (
    r"\b(in (the )?office|on ?site|hybrid|in person|(from|in|at) (our|the) (\w+ ){0,4}office)\b"
)
HOME_ADDRESS = (
    r"^(?!.*\bline\b)(what is )?(your )?"
    r"((full|complete|current|home|mailing|residential|permanent) )+(street )?address\b"
)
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
    elif _has(label, r"hispanic|latin[oax]") and not _has(label, r"\brace\b|racial"):
        key = "hispanic"  # asked apart from race, and never worked out from it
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
    if ("temporary" in label and _has(label, r"authori[sz]")) or _has(
        label, r"authori[sz]ation (and )?or (\w+ ){0,2}sponsor"
    ):
        return Resolution()  # two questions in one, and the profile only answers one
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


def _gpa_option(gpa: str, options: tuple[str, ...]) -> str:
    """The one range holding this GPA, or the GPA itself when no single range does."""
    mine = re.search(r"\d(\.\d+)?", gpa)
    if not mine:
        return gpa
    held = []
    for option in options:
        numbers = [float(n) for n in re.findall(r"\d\.\d+|\b[0-4]\b", option)]
        value = float(mine[0])
        if len(numbers) == 2:
            fits = min(numbers) <= value <= max(numbers)
        elif len(numbers) == 1 and re.search(r"<|under|below|less than", option, re.IGNORECASE):
            fits = value < numbers[0]
        elif len(numbers) == 1 and re.search(r"\+|>|above|over|higher|more", option, re.IGNORECASE):
            fits = value >= numbers[0]
        else:
            fits = numbers == [value]
        if fits:
            held.append(option)
    return held[0] if len(held) == 1 else gpa


def _date_option(date: str, options: tuple[str, ...]) -> str:
    """The one term or month holding this date, or the date itself when no single one does."""
    month, year = _month(date), _year(date)
    if not month or not year:
        return date
    mine = int(year) * 12 + MONTHS.index(month)
    held = []
    for option in options:
        found = re.fullmatch(
            r"(?:([a-z]+) )?((?:19|20)\d\d)(?: or (later|after|earlier|before))?", normalize(option)
        )
        if not found:
            continue
        term, its_year, open_end = found.groups()
        if term is None:
            first, last = 1, 12
        elif term in SEASONS:
            first, last = SEASONS[term]
        elif named := _month(term):
            first = last = MONTHS.index(named) + 1
        else:
            continue
        low, high = int(its_year) * 12 + first - 1, int(its_year) * 12 + last - 1
        if open_end in ("later", "after"):
            high = mine
        elif open_end:
            low = mine
        if low <= mine <= high:
            held.append(option)
    return held[0] if len(held) == 1 else date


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
    home = ""
    if f.get("address") and len(parts) > 1:
        region = f"{parts[1]} {f.get('postalCode', '')}".strip()
        home = f"{f['address']}, {parts[0]}, {region}"
    full = " ".join(x for x in (f.get("firstName"), f.get("lastName")) if x)
    middle = f.get("middleName", "")
    names = (f.get("firstName"), middle, f.get("lastName"))
    legal = " ".join(x for x in names if x)
    other = _has(label, NOT_YOUR_CONTACT)
    started, ends = school.get("start", ""), school.get("end", "")
    rules: list[tuple[str, str]] = [
        (r"^start date month", _month(started)),
        (r"^start date year", _year(started)),
        (r"^end date month", _month(ends)),
        (r"^end date year", _year(ends)),
        (LEGAL_NAME, legal),
        (r"^(legal )?middle initial", middle[:1]),
        (MIDDLE_NAME, middle),
        (r"^(legal )?first name|^given name", f.get("firstName", "")),
        (r"^(legal )?last name|^surname|^family name", f.get("lastName", "")),
        (r"preferred (first )?name|what .*(like|prefer) to be called", f.get("preferredName", "")),
        (r"^suffix", f.get("suffix", "")),
        (r"^(full |legal )?name$|^full name|^your name", full),
        (r"^e ?mail|email address", "" if other else f.get("email", "")),
        (r"phone|mobile number", "" if other else f.get("phone", "")),
        (r"linkedin", f.get("linkedin", "")),
        (r"git ?hub", f.get("github", "")),
        (r"website|portfolio|personal (site|url)|other (website|link)", f.get("website", "")),
        (r"date of birth|birth ?day", f.get("birthday", "")),
        (HOME_ADDRESS, home),
        (r"^(street )?address( line)?( 1)?$|^street", f.get("address", "")),
        (r"address( line)? 2", f.get("address2", "")),
        (r"address( line)? 3", f.get("address3", "")),
        (r"zip|postal code|^postal$", f.get("postalCode", "")),
        (r"^(home )?county( of residence)?$", f.get("county", "")),
        (r"^city", parts[0] if len(parts) > 1 else ""),
        (r"^state( province)?$|^province", parts[1] if len(parts) > 2 else ""),
        (r"^country( of residence)?$", _country(location)),
        (LOCATION, location),
        (SCHOOL, school.get("school", "")),
        (r"^degree", school.get("degree", "")),
        (r"^(major|discipline|field of study)|your major", school.get("major", "")),
        (GPA, school.get("gpa", "")),
        (GRADUATION, school.get("end", "")),
        (r"^current (company|employer)", job.get("company", "")),
        (r"^current (title|position|role)", job.get("title", "")),
        (
            r"(earliest|available|preferred) start date|when can you start|date of availability",
            f.get("startDate", ""),
        ),
        (r"(latest )?end date|available until", f.get("endDate", "")),
        (r"relocat", f.get("relocate", "")),
        (r"\bcommut(e|able|ing)\b", f.get("commute", "")),
    ]
    for pattern, value in rules:
        # Long questions are essays about a topic, not requests for that field.
        if _has(label, pattern) and len(label) < 90:
            if pattern == GPA:
                value = _gpa_option(value, question.options)
            elif pattern == GRADUATION:
                value = _date_option(value, question.options)
            return Resolution(value, "profile") if value else None
    return None


def _under(question: Question, pattern: str) -> bool:
    """Whether a title above the question matches."""
    return any(_has(normalize(title), pattern) for title in question.section.split("\n"))


def _someone_else(question: Question, label: str) -> bool:
    asked = _has(label, CONTACT) or _has(label, NAME_OR_EMPLOYER)
    return asked and _under(question, OTHERS_SECTION)


def _promise(question: Question, label: str) -> bool:
    """Answering it would sign or agree to something."""
    if _has(label, CONSENT):
        return True
    signing = _under(question, SIGNING) or _has(normalize(question.hint), SIGNING_NAME)
    if not signing:
        return False
    # A choice about who you are still follows your setting. Nothing else there is filled.
    return question.kind in ("text", "textarea") or not _has(label, DEMOGRAPHIC)


def learnable(question: Question) -> bool:
    """Whether what you typed there may be remembered."""
    label = normalize(question.label)
    return not (
        _promise(question, label) or _someone_else(question, label) or _has(label, SENSITIVE)
    )


def _declared(question: Question, label: str, request: ApplyRequest) -> Resolution | None:
    """Yes or no facts about you, answered only from what you set. None is some other question."""
    key = ""
    if (
        _has(label, OTHER_ROLES)
        and not _has(label, MORE_THAN_THAT)
        and not _under(question, SIGNING)
        and question.kind in ("radio", "select", "combobox", "listbox", "yesno")
    ):
        key = "otherRoles"
    elif _promise(question, label):
        return None
    elif _has(label, GOVERNMENT) and not _has(label, r"family|relative|spouse|contract"):
        key = "governmentWork"
    elif (
        len(set(re.findall(EMBARGOED, label))) >= 3
        and _has(label, r"citizen|residen|national")
        and not _has(label, rf"\bnot\b|{OTHER_EMBARGOED}")
    ):
        key = "embargoedCountry"
    else:
        return None
    value = request.profile.fields.get(key, "")
    return Resolution(value, "profile") if value else _saved(label, request) or Resolution()


def _which_yes(
    question: Question, label: str, request: ApplyRequest, found: Resolution
) -> Resolution:
    """A form may split "yes" into citizens and visa holders."""
    yeses = [o for o in question.options if normalize(o).startswith("yes")]
    if found.value != "Yes" or len(yeses) < 2 or _has(label, r"canada|united kingdom|\buk\b"):
        return found
    pattern = US_STATUS.get(request.profile.fields.get("usStatus", ""))
    fits = [o for o in yeses if pattern and _has(normalize(o), pattern)]
    return Resolution(fits[0], "profile") if len(fits) == 1 else Resolution()


def resolve(question: Question, request: ApplyRequest) -> Resolution:
    label = normalize(question.label)
    settings = request.settings
    if question.kind == "yours":  # a date in parts, or a search box: typing would not pick
        return Resolution(never=True)
    declared = _declared(question, label, request)
    if declared is not None:
        return declared
    if _promise(question, label) or _has(label, ACCOMMODATION):
        return Resolution(never=True)
    if _has(label, FOLLOW_UP) or _someone_else(question, label):
        return Resolution()  # it depends on an answer above it, or is about another person
    if _has(label, LOCATION) and _under(question, WORK_HISTORY):
        return Resolution()  # where a job was, not where you live, whatever you saved
    if _has(label, DEMOGRAPHIC):
        found = _demographic(label, request)
        if found.value is not None or found.never or settings.demographics != "mine":
            return found
        return _saved(label, request) or found
    authorization = _authorization(label, request)
    if authorization is not None:
        authorization = _which_yes(question, label, request, authorization)
        return authorization if authorization.value else _saved(label, request) or authorization
    if (
        question.kind not in ("text", "textarea", "checkbox")
        and _has(label, AGREES)
        and _has(label, IN_OFFICE)
        and not _has(label, r"relocat|commut")  # two questions in one
    ):
        value = request.profile.fields.get("inOffice", "")
        if value:
            return Resolution(value, "profile")
    if question.kind == "checkbox":
        return Resolution(never=True)  # a lone box is nearly always a promise
    if _has(label, r"how did you (hear|find|learn)|where did you (hear|find)|referral source"):
        if settings.heardFrom:
            return Resolution(settings.heardFrom, "setting")
        return _saved(label, request) or Resolution()
    if _has(
        label,
        r"(previously|ever) (been )?(employed|worked|work)|\breferred|former employee|"
        r"\b(currently|previously|ever)\b.{0,30}\bas an? (contract(or)?|contingent)"
        r"( or contingent)?( worker)? (at|for|with)\b",
    ):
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
    if _has(label, SENSITIVE):
        return None
    for item in request.answers:
        if normalize(item.question) == label and item.answer:
            return Resolution(item.answer, "saved")
    return None


_CODES = (
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO "
    "MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY"
)
_NAMES = (
    "alabama,alaska,arizona,arkansas,california,colorado,connecticut,delaware,"
    "district of columbia,florida,georgia,hawaii,idaho,illinois,indiana,iowa,kansas,"
    "kentucky,louisiana,maine,maryland,massachusetts,michigan,minnesota,mississippi,"
    "missouri,montana,nebraska,nevada,new hampshire,new jersey,new mexico,new york,"
    "north carolina,north dakota,ohio,oklahoma,oregon,pennsylvania,rhode island,"
    "south carolina,south dakota,tennessee,texas,utah,vermont,virginia,washington,"
    "west virginia,wisconsin,wyoming"
)
US_STATES = dict(zip(_CODES.split(), _NAMES.split(","), strict=True))


def _bracket(amount: float, options: tuple[str, ...] | list[str]) -> str | None:
    """The range of money holding this amount. On a shared edge, the range that starts there."""
    held: list[tuple[float, str]] = []
    for option in options:
        numbers = [
            float(n.replace(",", "")) * (1000 if k else 1)
            for n, k in re.findall(r"(\d[\d,]*(?:\.\d+)?)\s*([kK]\b)?", option)
        ]
        if "$" not in option or not numbers:
            continue
        low, high = min(numbers), max(numbers)
        if len(numbers) == 1:
            if re.search(r"under|below|less than|up to", option, re.IGNORECASE):
                low = 0.0
            elif re.search(r"\+|over|above|more", option, re.IGNORECASE):
                high = float("inf")
        if low <= amount <= high:
            held.append((low, option))
    return max(held)[1] if held else None


def choose(value: str, options: tuple[str, ...] | list[str]) -> str | None:
    """The option that means this value, or None. It never settles for a near miss."""
    wanted = normalize(value)
    named = [(o, normalize(o)) for o in options]
    named = [(o, n) for o, n in named if n and not _has(n, PLACEHOLDER)]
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
    if re.fullmatch(r"\d+(\.\d+)?", value) and (found := _bracket(float(value), options)):
        return found
    if state := US_STATES.get(value):
        same = [o for o, n in named if n == state]
        if same:
            return only(same)
    words = set(wanted.split())
    # "East Asian" is "Asian (Not Hispanic or Latino)": every word before the bracket is ours.
    heads = [(o, normalize(o.split("(")[0])) for o, _ in named]
    inside = [o for o, head in heads if head and set(head.split()) <= words]
    if inside:
        return only(inside)
    return only([o for o, n in named if n.startswith(wanted + " ")])
