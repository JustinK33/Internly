import pytest
from factory import FIELDS, request

from apply.answers import Question, choose, resolve
from apply.salary import hourly_range


def value(label: str, kind: str = "text", **kwargs: object) -> str | None:
    kwargs.setdefault("fields", FIELDS | {"startDate": "June 2027"})
    return resolve(Question(label, kind), request(**kwargs)).value  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "label,expected",
    [
        ("First Name*", "Sam"),
        ("Legal Last Name", "Example"),
        ("Full name✱", "Sam Example"),
        ("Email", "sam@example.com"),
        ("Phone ✱", "+15550100"),
        ("LinkedIn Profile", "https://linkedin.com/in/sam-example"),
        ("School", "State University"),
        ("Expected graduation date", "May 2028"),
        ("Current company", "Initech"),
        ("City", "Springfield"),
        ("State", "IL"),
        ("Country", "United States"),
        ("Current location", "Springfield, IL, USA"),
        ("What is your current location? *", "Springfield, IL, USA"),
        ("Please provide your date of availability.*", "June 2027"),
        ("Which school do you attend?✱", "State University"),
        ("When are you graduating? Please list the full month and year", "May 2028"),
        ("End date month", "May"),
        ("End date year", "2028"),
        ("Phone number (include country code)", "+15550100"),
    ],
)
def test_profile_questions(label: str, expected: str) -> None:
    assert value(label) == expected


@pytest.mark.parametrize(
    "label,expected",
    [
        ("Are you legally authorized to work in the United States?", "Yes"),
        ("Are you eligible to work in the US?", "Yes"),
        ("Will you now or in the future require visa sponsorship?", "No"),
        ("Do you require sponsorship for employment?", "No"),
        ("Are you authorized to work in the US without sponsorship?", "Yes"),
        ("Can you work here without the need for visa sponsorship?", "Yes"),
        ("Are you authorized to work in Canada?", None),
        ("Are you authorized to work in Germany?", None),
        ("Are you not authorized to work in the US?", None),
        ("Do you require sponsorship to work in the United Kingdom?", None),
    ],
)
def test_work_authorization_comes_only_from_what_you_set(label: str, expected: str | None) -> None:
    assert value(label, "yesno") == expected


@pytest.mark.parametrize(
    "label",
    [
        "Are you legally authorized to work in the United States?",
        "Will you require sponsorship?",
        "Gender",
        "Race / Ethnicity",
        "Veteran status",
        "Disability status",
    ],
)
def test_a_blank_sensitive_field_stays_unknown(label: str) -> None:
    assert value(label, "select", fields={"firstName": "Sam"}) is None


@pytest.mark.parametrize(
    "label,kind",
    [
        ("I certify that the information above is true", "checkbox"),
        ("Signature", "text"),
        ("I consent to the privacy policy", "radio"),
        ("I agree to receive text messages", "checkbox"),
        ("Acknowledgement of our arbitration agreement", "select"),
        ("Subscribe me to news", "checkbox"),
        ("Full name (e-sign)", "text"),
        ("Your name (to sign)", "text"),
        ("Full name - eSignature", "text"),
        ("Sign here", "text"),
        ("Type your name to sign below", "text"),
        ("Sign your name", "text"),
        ("eSignature", "text"),
        ("E-sign", "text"),
        ("Type your full name to sign", "text"),
        ("Initial here", "text"),
        ("Applicant initial", "text"),
        ("I hereby declare", "text"),
        ("I, the undersigned", "text"),
        ("I've read the policy", "radio"),
        ("Initials*", "text"),
        ("Do you need any adjustments for a disability?", "yesno"),
        ("Do you require adjustments to the interview process?", "yesno"),
        ("Will you need assistance with the application?", "yesno"),
        ("Do you need assistance during the interview?", "yesno"),
        ("Do you require reasonable accommodation?", "yesno"),
        ("Accommodation request", "text"),
    ],
)
def test_consent_is_never_given(label: str, kind: str) -> None:
    result = resolve(Question(label, kind), request(answers=[(label, "Yes")]))
    assert result.value is None and result.never


def test_an_affirmative_action_question_is_not_consent() -> None:
    label = "As an affirmative action employer we ask: veteran status"
    assert value(label, "select") == "No"


@pytest.mark.parametrize(
    "label",
    [
        "Middle initials",
        "Attestation experience",
        "Can you accommodate night shifts?",
        "Have you worked in accommodation?",
    ],
)
def test_a_word_that_only_looks_like_a_promise(label: str) -> None:
    assert not resolve(Question(label, "text"), request()).never


@pytest.mark.parametrize(
    "label,expected",
    [
        ("Primary phone (no extension)", "+15550100"),
        ("Phone number without extension", "+15550100"),
        ("Email (we will use this to reference your application)", "sam@example.com"),
    ],
)
def test_your_own_contact_details_are_still_given(label: str, expected: str) -> None:
    assert value(label) == expected


@pytest.mark.parametrize(
    "label",
    [
        "Manager's phone",
        "Guardian email",
        "Parent phone number",
        "Recommender email",
        "Professor's email",
        "Ref 1 phone",
        "Contact 2 email",
    ],
)
def test_somebody_elses_contact_details_are_left_to_you(label: str) -> None:
    assert value(label) is None


@pytest.mark.parametrize(
    "label",
    [
        "Do you have temporary work authorisation?",
        "Are you authorized to work in the US on a temporary basis?",
    ],
)
def test_temporary_authorization_is_left_to_you(label: str) -> None:
    assert value(label, "yesno") is None


@pytest.mark.parametrize(
    "title,signed",
    [
        ("Electronic Signature of Applicant", True),
        ("Applicant Certification Statement", True),
        ("Applicant Acknowledgement and Agreement", True),
        ("Certification Engineer Intern", False),
        ("Signature Aviation - Intern", False),
    ],
)
def test_the_title_of_a_signature_block(title: str, signed: bool) -> None:
    question = Question("Full name", "text", section=title)
    assert resolve(question, request()).never == signed


@pytest.mark.parametrize(
    "label",
    ["Name", "Full name", "Your name", "First name", "Legal last name", "Current company"],
)
def test_a_name_under_references_is_not_yours(label: str) -> None:
    question = Question(label, "text", section="Professional references")
    assert resolve(question, request(answers=[(label, "Yes")])).value is None


def test_demographic_modes() -> None:
    assert value("Gender", "select") == "Male"
    assert value("Gender", "select", demographics="decline") == "Decline to answer"
    assert value("Gender", "select", demographics="blank") is None
    assert value("Are you Hispanic or Latino?", "select") is None  # not inferred from ethnicity


def test_saved_answers_and_essays() -> None:
    saved = [("Why do you want to work here?", "Because.")]
    assert value("Why do you want to work here?", "textarea", answers=saved) is None
    assert value("Why do you want to work here?", "textarea", answers=saved, essays="saved") == (
        "Because."
    )
    assert value("why do you WANT to work here", "text", answers=saved) == "Because."
    assert value("Favourite color?") is None


def test_settings_answer_the_questions_they_cover() -> None:
    assert value("How did you hear about us?", "select") is None
    assert value("How did you hear about us?", "select", heardFrom="LinkedIn") == "LinkedIn"
    assert value("Have you previously worked at Acme?", "yesno") is None
    assert value("Have you previously worked at Acme?", "yesno", previousEmployee="no") == "No"


@pytest.mark.parametrize(
    "pay,expected",
    [
        ("$40-$50/hr", (40, 50)),
        ("$45 - 55 per hour", (45, 55)),
        ("$8,000/month", (46.15, 46.15)),
        ("$104k - $124k a year", (50, 59.62)),
        ("Paid - amount undisclosed", None),
        ("", None),
    ],
)
def test_posted_pay_is_read_as_an_hourly_range(pay: str, expected: tuple[float, float]) -> None:
    found = hourly_range(pay)
    assert (found and tuple(round(x, 2) for x in found)) == expected


PAY = FIELDS | {"hourlyPay": "30", "minHourly": "25", "yearlySalary": "70000"}


@pytest.mark.parametrize(
    "label,pay,settings,expected",
    [
        ("Desired hourly rate", "$40-$50/hr", {}, "45"),
        ("Desired hourly rate", "$40-$50/hr", {"salaryRange": "low"}, "40"),
        ("Desired hourly rate", "$40-$50/hr", {"salaryRange": "high"}, "50"),
        ("Desired annual salary", "$40-$50/hr", {}, "93600"),
        ("Desired hourly rate", "$20-$28/hr", {}, "25"),  # midpoint 24 is under the lowest
        ("Desired hourly rate", "$18-$20/hr", {}, None),
        ("Desired hourly rate", "$18-$20/hr", {"belowMinimum": "minimum"}, "25"),
        ("Desired hourly rate", "", {}, "30"),
        ("Salary expectations", "", {}, "70000"),
        ("Desired hourly rate", "", {"salaryNoRange": "ask"}, None),
    ],
)
def test_salary(label: str, pay: str, settings: dict[str, str], expected: str | None) -> None:
    assert value(label, fields=PAY, pay=pay, **settings) == expected


@pytest.mark.parametrize(
    "wanted,options,expected",
    [
        ("Yes", ["Select...", "Yes, I am authorized", "No, I am not"], "Yes, I am authorized"),
        ("No", ["Yes", "No, I do not have a disability", "I do not want to answer"], 1),
        ("No", ["I am a veteran", "I am not a veteran", "Decline to self-identify"], 1),
        ("Male", ["Female", "Male", "Decline to self-identify"], "Male"),
        ("East Asian", ["White (Not Hispanic)", "Asian (Not Hispanic or Latino)"], 1),
        ("Decline to answer", ["Male", "I don't wish to answer"], 1),
        ("United States", ["United States +1", "United Kingdom +44"], "United States +1"),
        ("Maybe", ["Yes", "No"], None),
        ("No", ["-- No answer --", "No, I do not have a disability"], 1),
        ("No", ["-- No answer --"], None),
        ("No", ["OPT", "H1B", "TN", "None", "Other"], "None"),
        ("Bachelor of Science", ["Associate's Degree", "Bachelor's Degree"], 1),
        ("BS", ["Bachelor's Degree", "Master's Degree"], 0),
        ("MS", ["Bachelor's Degree", "Master's Degree"], 1),
        ("Yes", ["Yes, full time", "Yes, part time"], None),
    ],
)
def test_choose(wanted: str, options: list[str], expected: str | int | None) -> None:
    if isinstance(expected, int):
        expected = options[expected]
    assert choose(wanted, options) == expected


BRACKETS = [f"${low},000\u2013${low + 10},000" for low in range(30, 110, 10)]


@pytest.mark.parametrize(
    "amount,options,expected",
    [
        ("93600", BRACKETS, "$90,000\u2013$100,000"),
        ("90000", BRACKETS, "$90,000\u2013$100,000"),
        ("110000", BRACKETS, "$100,000\u2013$110,000"),
        ("25000", BRACKETS, None),
        ("25000", ["Under $30,000", "$30,000 - $40,000"], "Under $30,000"),
        ("150000", ["$90k-$100k", "$100k+"], "$100k+"),
        ("45", ["$30-$40/hr", "$40-$50/hr"], "$40-$50/hr"),
        ("4", ["0-2", "3-5"], None),
    ],
)
def test_an_amount_picks_the_range_it_is_in(
    amount: str, options: list[str], expected: str | None
) -> None:
    assert choose(amount, options) == expected


def test_a_whole_address_and_commuting_come_from_the_profile() -> None:
    mine = FIELDS | {"address": "1 Main Street", "postalCode": "62701", "commute": "Yes"}
    asked = request(fields=mine)
    home = resolve(Question("What is your current home address?*", "text"), asked)
    assert home.value == "1 Main Street, Springfield, IL 62701"
    near = "Are you within a commutable distance from the office location?"
    assert resolve(Question(near, "combobox"), asked).value == "Yes"
    assert resolve(Question(near, "combobox"), request()).value is None
    assert resolve(Question("What is your current home address?", "text"), request()).value is None


OFFICE = (
    "This role requires working from our New York City office 4\u20135 days per week. "
    "Are you comfortable with this in-office schedule?*"
)


def test_working_in_the_office_is_its_own_setting() -> None:
    mine = request(fields=FIELDS | {"inOffice": "Yes"})
    assert resolve(Question(OFFICE, "yesno"), mine).value == "Yes"
    assert resolve(Question(OFFICE, "yesno"), request()).value is None
    assert resolve(Question(OFFICE, "textarea"), mine).value is None
    both = "Are you willing to relocate and work on site?"
    assert resolve(Question(both, "yesno"), mine).value is None


@pytest.mark.parametrize(
    "label,expected",
    [
        ("Full Legal Name*", "Sam Quinn Example"),
        ("Legal name", "Sam Quinn Example"),
        ("Legal full name", "Sam Quinn Example"),
        ("Your full legal name", "Sam Quinn Example"),
        ("Full name (including middle name)", "Sam Quinn Example"),
        ("Name (First, Middle, Last)", "Sam Quinn Example"),
        ("Full name", "Sam Example"),
        ("Name", "Sam Example"),
        ("Middle name", "Quinn"),
        ("Legal middle initial", "Q"),
        ("Legal first name", "Sam"),
        ("Legal last name", "Example"),
    ],
)
def test_legal_name_takes_the_middle_name(label: str, expected: str | None) -> None:
    assert value(label, fields=FIELDS | {"middleName": "Quinn"}) == expected


def test_legal_name_without_a_middle_name() -> None:
    assert value("Full Legal Name*") == "Sam Example"
    assert value("Middle name") is None
    assert value("Middle initial") is None


@pytest.mark.parametrize("label", ["Full Legal Name", "Middle name"])
@pytest.mark.parametrize("section", ["References", "Applicant Signature"])
def test_legal_name_of_others_or_as_signature_stays_blank(label: str, section: str) -> None:
    question = Question(label, "text", section=section)
    assert resolve(question, request(fields=FIELDS | {"middleName": "Quinn"})).value is None


@pytest.mark.parametrize("label", ["Preferred Name", "Preferred Name / Nickname"])
def test_preferred_is_not_referred(label: str) -> None:
    assert value(label, fields=FIELDS | {"preferredName": "Sammy"}) == "Sammy"
    assert value("Preferred office", "select") is None


CONTRACTOR = "Are you currently working as a contract or contingent worker at Acme Tech?*"
OTHER = (
    "I authorize the Acme Tech Talent Acquisition team to consider me for other job opportunities "
    "within Acme Tech in addition to the specific job I am applying for.*"
)
EXPORT = (
    "Is your most recent country of (1) citizenship or (2) permanent residency one of the "
    "following countries: North Korea; Syria; Iran; or Cuba?*"
)
GOV = "Do you currently, or have you in the last 10 years, worked for the US government?"


def answer(label: str, fields: dict[str, str], kind: str = "radio", **kwargs: object) -> object:
    question = Question(label, kind, **kwargs)  # type: ignore[arg-type]
    return resolve(question, request(fields=fields, previousEmployee="no")).value


def test_a_contingent_worker_follows_the_previous_employee_setting() -> None:
    assert answer(CONTRACTOR, {}) == "No"


@pytest.mark.parametrize(
    "label,key",
    [
        (OTHER, "otherRoles"),
        (EXPORT, "embargoedCountry"),
        (GOV, "governmentWork"),
        ("Prior US Government Employment?*", "governmentWork"),
        ("Have you previously been employed by the federal government?", "governmentWork"),
    ],
)
def test_declarations_come_only_from_your_profile(label: str, key: str) -> None:
    assert answer(label, {}) is None
    assert answer(label, {key: "Yes"}) == "Yes"
    assert answer(label, {key: "No"}) == "No"


@pytest.mark.parametrize(
    "label",
    [
        OTHER + " and I agree to the privacy policy",
        EXPORT.replace("Cuba", "Cuba; Russia"),
        "Has a family member worked for the US government?",
    ],
)
def test_a_wider_declaration_is_left_to_you(label: str) -> None:
    fields = {"otherRoles": "Yes", "embargoedCountry": "No", "governmentWork": "No"}
    assert resolve(Question(label, "radio"), request(fields=fields)).value is None


def test_a_lone_box_for_other_jobs_is_never_ticked() -> None:
    assert answer(OTHER, {"otherRoles": "Yes"}, "checkbox") is None


WORK = "Are you currently authorized to work for any employer in the United States?*"
STATUSES = (
    "Yes - I have US work authorization as a Citizen or US Permanent Resident / Green Card Holder",
    "Yes - I have US work authorization via a non-immigrant visa (e.g. F-1, H-1B, L-1, TN)",
    "No - I am not currently authorized to work in the US",
)


@pytest.mark.parametrize(
    "status,expected",
    [("Citizen or permanent resident", STATUSES[0]), ("Visa", STATUSES[1]), ("", None)],
)
def test_which_yes_follows_your_work_status(status: str, expected: str | None) -> None:
    fields = {"authorizedUS": "Yes", "usStatus": status}
    assert answer(WORK, fields, options=STATUSES) == expected


GPAS = ("3.7 - 4.0", "3.3 - 3.69", "3.0 - 3.29", "2.7 - 2.99", "< 2.7")
GRADUATIONS = (
    "December 2028 or later",
    "Spring 2028",
    "December 2027",
    "Spring 2027",
    "December 2026",
    "Spring 2026 or earlier",
)


def school_answer(label: str, options: tuple[str, ...], **school: str) -> str | None:
    data = request()
    data.profile.education[0].update(school)
    return resolve(Question(label, "radio", options), data).value


@pytest.mark.parametrize(
    "gpa,expected",
    [("3.85", GPAS[0]), ("3.3", GPAS[1]), ("3.12/4.0", GPAS[2]), ("2.4", GPAS[4])],
)
def test_a_gpa_picks_its_range(gpa: str, expected: str) -> None:
    label = "Please specify the overall average grade (GPA) for your last/current degree:*"
    assert school_answer(label, GPAS, gpa=gpa) == expected


@pytest.mark.parametrize(
    "end,expected",
    [
        ("May 2028", "Spring 2028"),
        ("Dec 2027", "December 2027"),
        ("May 2029", "December 2028 or later"),
        ("May 2025", "Spring 2026 or earlier"),
    ],
)
def test_a_graduation_date_picks_its_term(end: str, expected: str) -> None:
    label = "What is Your Expected Graduation Date?*"
    assert school_answer(label, GRADUATIONS, end=end) == expected


def test_county_comes_from_your_address() -> None:
    assert value("County*", fields=FIELDS | {"county": "Sangamon"}) == "Sangamon"
    assert value("County*") is None
    assert value("Country", fields={"county": "Sangamon"}) is None
