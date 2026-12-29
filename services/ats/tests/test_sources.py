"""One parser for each platform. The pages here are small invented copies of the real shapes."""

import asyncio
import json
from urllib.parse import quote

import httpx2 as httpx
import pytest

from ats import posting

LONG = "We need Python and SQL. " * 10
UUID = "00000000-1111-2222-3333-444444444444"


async def public(host: str) -> list[str]:
    return ["93.184.216.34"]


def read(url: str, pages: dict[str, httpx.Response]) -> tuple[str, list[httpx.Request]]:
    """The text, or the reason there is none, and every request that was made."""
    asked: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return pages.get(str(request.url), httpx.Response(404))

    async def run() -> str:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            try:
                return await posting.description(url, client, public)
            except posting.NotFound as error:
                return f"NOT FOUND: {error}"

    return asyncio.run(run()), asked


def page(body: str) -> httpx.Response:
    return httpx.Response(200, text=f"<html><body>{body}</body></html>")


def data(body: object) -> httpx.Response:
    return httpx.Response(200, json=body)


def test_successfactors_keeps_the_job_and_drops_its_buttons_and_scripts() -> None:
    url = "https://jobs.acme.example/job/Intern/123/"
    body = (
        "<script>j2w.init({});</script><div class='menu'>Home</div>"
        f"<div class='job'><div><p>{LONG}</p></div>"
        "<script>var hidden = 1;</script><div class='applylink pull-right'>"
        "<a class='btn apply'>Apply now</a></div><ul><li>Rust</li></ul></div><div>Footer</div>"
    )
    text, _ = read(url, {url: page(body)})
    assert text.startswith("We need Python") and text.endswith("• Rust")
    assert "Apply" not in text and "hidden" not in text and "Footer" not in text

    text, _ = read(url, {url: page(body.replace("j2w.", "other."))})
    assert text.startswith("NOT FOUND")


@pytest.mark.parametrize(
    "url",
    [
        f"https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html"
        f"?cid={UUID}&jobId=92_1&requisitionId=92_1",
    ],
)
def test_adp_workforce_now(url: str) -> None:
    api = (
        "https://workforcenow.adp.com/mascsr/default/careercenter/public/events/staffing/v1/"
        f"job-requisitions/92_1?cid={UUID}"
    )
    text, _ = read(url, {api: data({"requisitionDescription": f"<p>{LONG}</p>"})})
    assert text.startswith("We need Python")


SITE = "https://myjobs.adp.com/public/staffing/v1/career-site/acme"
DETAIL = "https://my.adp.com/myadp_prefix/mycareer/public/staffing/v1/job-requisitions/500"
JOB = {"jobRequisitions": [{"jobDescription": f"<p>{LONG}</p>", "jobQualifications": "<p>Go</p>"}]}


@pytest.mark.parametrize(
    "url",
    ["https://myjobs.adp.com/acme/job/500", "https://myjobs.adp.com/acme/cx/job-details?reqId=500"],
)
def test_adp_myjobs_sends_its_anonymous_token_to_adp_only(url: str) -> None:
    # A host named by the answer is never followed.
    site = data({"myJobsToken": "abc+/=", "host": "evil.example"})
    text, asked = read(url, {SITE: site, DETAIL: data(JOB)})
    assert "We need Python" in text and text.endswith("Go")
    assert [r.url.host for r in asked] == ["myjobs.adp.com", "my.adp.com"]
    assert asked[1].headers["myjobstoken"] == "abc+/="


@pytest.mark.parametrize("step", [SITE, DETAIL])
def test_a_redirect_on_a_token_request_is_refused(step: str) -> None:
    moved = httpx.Response(302, headers={"location": "https://elsewhere.example/x"})
    pages = {SITE: data({"myJobsToken": "abc"}), DETAIL: data(JOB), step: moved}
    text, asked = read("https://myjobs.adp.com/acme/job/500", pages)
    assert text.startswith("NOT FOUND")
    assert all(r.url.host != "elsewhere.example" for r in asked)


def test_a_strange_token_is_never_sent() -> None:
    pages = {SITE: data({"myJobsToken": "a\r\nx: y"}), DETAIL: data(JOB)}
    text, asked = read("https://myjobs.adp.com/acme/job/500", pages)
    assert text.startswith("NOT FOUND") and len(asked) == 1


def test_avature_reads_every_details_block_after_its_redirect() -> None:
    url = "https://acme.avature.net/en_US/jobs/JobDetail/7"
    moved = "https://jobs.acme.example/en_US/jobs/JobDetail/7"
    body = (
        "<article class='article article--details '><h3>General</h3>"
        f"<div>{LONG}</div></article><article class='article article--actions'>Apply</article>"
        "<article class='article article--details col'><p>Duties</p></article>"
    )
    text, _ = read(
        url,
        {url: httpx.Response(301, headers={"location": moved}), moved: page(body)},
    )
    assert text.startswith("## General\nWe need") and text.endswith("Duties")
    assert "Apply" not in text


CSOD = "https://acme.csod.com/ux/ats/careersite/4/home/requisition/39?c=acme"
CSOD_API = "https://acme.csod.com/services/x/job-requisition/v2/requisitions/39/jobDetails"


def test_cornerstone_reads_with_the_pages_token_on_the_same_host() -> None:
    url = "https://acme.csod.com/ux/ats/careersite/4/requisition/39/application?c=acme"
    token = 'csod.context={"token":"aa.bb-cc_dd","endpoints":{"cloud":"https://evil.example/"}};'
    answer = data({"data": {"externalDescription": f"<p>{LONG}</p>"}})
    text, asked = read(url, {CSOD: page(token), CSOD_API + "?cultureId=1": answer})
    assert text.startswith("We need Python")
    assert asked[1].headers["authorization"] == "Bearer aa.bb-cc_dd"
    assert {r.url.host for r in asked} == {"acme.csod.com"}

    moved = httpx.Response(302, headers={"location": "https://elsewhere.example/x"})
    text, asked = read(url, {CSOD: page(token), CSOD_API + "?cultureId=1": moved})
    assert text.startswith("NOT FOUND") and len(asked) == 2


ORACLE = "https://x.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/26"
ORACLE_API = (
    "https://x.fa.us2.oraclecloud.com/hcmRestApi/resources/latest/"
    "recruitingCEJobRequisitionDetails?expand=all&onlyData=true&finder="
    + quote('ById;Id="26",siteNumber=CX_1', safe="")
)


def test_oracle() -> None:
    item = {
        "ExternalDescriptionStr": f"<p>{LONG}</p>",
        "ExternalQualificationsStr": "<p>Degree</p>",
        "ExternalResponsibilitiesStr": "<p>Code</p>",
        "InternalQualificationsStr": "<p>Secret</p>",
    }
    text, _ = read(ORACLE, {ORACLE_API: data({"items": [item]})})
    assert "Degree" in text and "Code" in text and "Secret" not in text
    text, _ = read(ORACLE, {ORACLE_API: data({"items": []})})
    assert "no longer" in text


def test_ukg() -> None:
    url = f"https://acme.rec.pro.ukg.net/A1/JobBoard/{UUID}/OpportunityDetail?opportunityId={UUID}"
    found = {
        "Description": f"<p>{LONG}</p>",
        "SkillCriteria": [{"Description": "Kotlin"}],
        "EducationCriteria": [],
    }
    script = f"<script>new US.Opportunity.CandidateOpportunityDetail({json.dumps(found)});</script>"
    text, _ = read(url, {url: page(script)})
    assert text.startswith("We need Python") and text.endswith("• Kotlin")


def test_workable() -> None:
    api = "https://apply.workable.com/api/v2/accounts/acme-co/jobs/EB77"
    body = {"description": f"<p>{LONG}</p>", "requirements": "<p>Swift</p>"}
    for url in (
        "https://apply.workable.com/acme-co/j/EB77/apply",
        "https://apply.workable.com/acme-co/j/EB77",
    ):
        text, _ = read(url, {api: data(body)})
        assert "We need Python" in text and text.endswith("Swift")


def test_paycor() -> None:
    url = "https://recruitingbypaycor.com/career/JobIntroduction.action?clientId=ab&id=cd"
    body = f"<div>Menu</div><div id='gnewtonJobDescriptionText'><p>{LONG}</p></div><div>No</div>"
    text, _ = read(url, {url: page(body)})
    assert text == LONG.strip()


def test_clearcompany() -> None:
    url = f"https://acme.clearcompany.com/careers/jobs/{UUID}/apply"
    shell = f"https://apply.clearcompany.com/acme?jobId={UUID}"
    api = f"https://careers-api.clearcompany.com/v1/{UUID}/{UUID}"
    script = f"<script src='https://evil.example/x.js' data-site-id='{UUID}'></script>"
    text, _ = read(url, {shell: page(script), api: data({"description": f"<p>{LONG}</p>"})})
    assert text.startswith("We need Python")

    hostile = "<script data-site-id='../../admin'></script>"
    text, asked = read(url, {shell: page(hostile)})
    assert text.startswith("NOT FOUND") and len(asked) == 1


def test_taleo() -> None:
    url = "https://acme.taleo.net/careersection/ex/jobdetail.ftl?job=26"
    part = "!*!" + quote(f'<p style="margin\\:0">{LONG}</p>')
    value = "!|!".join(["ftlx0", part, "other", part, "!*!" + quote("<p>Java</p>")])
    hidden = f'<input type="hidden" id="initialHistory" value="{value.replace("!", "&#33;")}" />'
    text, _ = read(url, {url: page(hidden)})
    assert text == f"{LONG.strip()}\nJava"


def test_smartrecruiters() -> None:
    api = "https://api.smartrecruiters.com/v1/companies/Acme/postings/744"
    sections = {
        "jobDescription": {"title": "Job Description", "text": f"<p>{LONG}</p>"},
        "qualifications": {"title": "Qualifications", "text": "<p>Scala</p>"},
        "videos": {"urls": []},
    }
    text, _ = read(
        "https://jobs.smartrecruiters.com/Acme/744-intern",
        {api: data({"jobAd": {"sections": sections}})},
    )
    assert text.startswith("## Job Description") and text.endswith("## Qualifications\nScala")


def test_itw_is_read_from_the_address_that_still_works() -> None:
    real = "https://careers.itw.com/us/en/job/JR1"
    ld = json.dumps({"@type": "JobPosting", "description": LONG})
    text, _ = read(
        "https://careers.itw.com/global/en/job/JR1",
        {real: page(f'<script type="application/ld+json">{ld}</script>')},
    )
    assert text.startswith("We need Python")


@pytest.mark.parametrize(
    "header", [{"cf-mitigated": "challenge"}, {"x-amzn-waf-action": "challenge"}]
)
@pytest.mark.parametrize("status", [200, 202, 403])
def test_a_challenge_is_handed_to_the_person_and_not_retried(
    header: dict[str, str], status: int
) -> None:
    url = "https://careers.example/job/1"
    text, asked = read(url, {url: httpx.Response(status, headers=header)})
    assert "paste" in text and len(asked) == 1


@pytest.mark.parametrize(
    "url",
    [
        "https://evilmyworkdayjobs.com/careers/job/NY/Intern_1",
        "https://acme.wd1.myworkdayjobs.com.evil.example/careers/job/NY/Intern_1",
        "https://acme.wd1.myworkdayjobs.com/careers/job/%2e%2e%2fadmin/Intern_1",
        "https://boards.greenhouse.io/../jobs/1",
        "https://jobs.lever.co/acme/a%2F..%2Fb",
        "https://evilcsod.com/ux/ats/careersite/4/requisition/39?c=acme",
        "https://acme.csod.com/ux/ats/careersite/4/requisition/39?c=a%26b",
        "https://eviloraclecloud.com/hcmUI/CandidateExperience/en/sites/CX/job/1",
        'https://x.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX/job/1",x=1',
        "https://myjobs.adp.com/a%2F..%2Fb/job/500",
        "https://myjobs.adp.com/acme/cx/job-details?reqId=5/../../x",
        "https://myjobs.adp.com.evil.example/acme/job/500",
        "https://apply.workable.com/..%2F/j/EB77",
        "https://workforcenow.adp.com/x.html?cid=../a&jobId=1",
        "https://jobs.smartrecruiters.com/a%2Fb/744",
        "https://a.b.clearcompany.com/careers/jobs/not-a-uuid",
    ],
)
def test_a_hostile_link_is_only_ever_read_as_the_page_it_is(url: str) -> None:
    _, asked = read(url, {})
    assert [str(r.url) for r in asked] == [str(httpx.URL(url))]


@pytest.mark.parametrize(
    "url",
    ["https://evil.example\\@acme.csod.com/a", "https://user@jobs.lever.co/a/b"],
)
def test_a_confusing_address_is_not_opened(url: str) -> None:
    text, asked = read(url, {})
    assert text.startswith("NOT FOUND") and not asked


@pytest.mark.parametrize(
    "piece, sent",
    [
        ("Montréal", "Montr%C3%A9al"),
        ("Intern-[2027]|AI", "Intern-%5B2027%5D%7CAI"),
        ("R%26D", "R%26D"),
    ],
)
def test_a_workday_title_with_other_characters_still_uses_the_feed(piece: str, sent: str) -> None:
    feed = f"https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/careers/job/NY/{sent}"
    info = {"jobPostingInfo": {"jobDescription": f"<p>{LONG}</p>"}}
    url = f"https://acme.wd1.myworkdayjobs.com/careers/job/NY/{piece}"
    text, _ = read(url, {feed: data(info)})
    assert text.startswith("We need Python")


def test_a_workday_path_with_a_backslash_is_not_put_in_the_feed() -> None:
    _, asked = read("https://acme.wd1.myworkdayjobs.com/careers/job/NY/a\\..\\b", {})
    assert all("/wday/cxs/" not in str(r.url) for r in asked)


def test_half_a_character_in_a_description_is_replaced() -> None:
    url = "https://careers.example/job"
    ld = json.dumps({"@type": "JobPosting", "description": LONG + "\ud800"})
    text, _ = read(url, {url: page(f'<script type="application/ld+json">{ld}</script>')})
    assert text.startswith("We need Python") and text.encode()


def test_data_nested_too_deeply_is_not_understood() -> None:
    url = "https://careers.example/job"
    script = f'<script type="application/ld+json">{"[" * 100_000}</script>'
    text, _ = read(url, {url: page(script)})
    assert "understood" in text


def test_an_address_that_cannot_be_used_is_not_reached() -> None:
    url = "https://careers.example/job"
    moved = httpx.Response(302, headers={"location": "/a\x01b"})
    for link, pages in ((url, {url: moved}), (url + "\x01", {})):
        text, _ = read(link, pages)
        assert "reached" in text


@pytest.mark.parametrize("tag", ["img", "input", "br", "hr", "meta", "link"])
def test_an_apply_element_without_an_end_does_not_hide_the_rest(tag: str) -> None:
    url = "https://jobs.acme.example/job/1"
    body = f"j2w.<div class='job'><{tag} class='apply'><p>{LONG}</p></div>"
    text, _ = read(url, {url: page(body)})
    assert text == LONG.strip()
