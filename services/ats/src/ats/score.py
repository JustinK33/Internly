"""Keywords are worth 60, being easy to parse 25 and the writing 15."""

import re

from ats import keywords
from ats.extract import Resume
from ats.models import Part, Result

HEADINGS = {
    "Experience": r"(work |professional |relevant )?experience|employment( history)?",
    "Education": r"education",
    "Skills": r"(technical |core )?skills( and .*)?|technologies",
}
VERBS = frozenset(
    """accelerated achieved added analyzed architected audited automated boosted built collaborated
    configured consolidated containerized coordinated created cut debugged decreased delivered
    deployed designed developed diagnosed directed documented drove eliminated enabled engineered
    enhanced established evaluated expanded fixed founded generated implemented improved increased
    integrated introduced investigated launched led maintained managed mentored migrated modeled
    modernized monitored optimized orchestrated organized overhauled owned partnered performed
    pioneered planned presented produced profiled programmed prototyped provisioned published
    rebuilt redesigned reduced refactored released replaced researched resolved restructured
    reviewed rewrote scaled secured shipped simplified solved spearheaded standardized started
    streamlined strengthened supported tested trained transformed tuned unified upgraded used
    validated verified wrote""".split()
)
BULLET = re.compile(r"^\s*[•▪‣◦●\-*–]\s*")


def _bullets(text: str) -> list[str]:
    lines = text.splitlines()
    marked = [BULLET.sub("", line) for line in lines if BULLET.match(line)]
    # Some exports lose the bullet marks, then every full line stands in for one.
    return marked if len(marked) >= 3 else [line for line in lines if len(line.split()) >= 7]


def _formatting(resume: Resume, fixes: list[str]) -> int:
    points = 10  # it has selectable text, or it would not have got this far
    lines = [line.strip().rstrip(":").lower() for line in resume.text.splitlines()]
    for name, pattern in HEADINGS.items():
        if any(re.fullmatch(pattern, line) for line in lines):
            points += 3
        else:
            fixes.append(f"Add a section headed {name}.")
    if resume.images:
        fixes.append("Remove pictures and icons, parsers cannot read them.")
    else:
        points += 2
    if resume.tables or resume.columns:
        fixes.append("Use one column with no tables.")
    else:
        points += 4
    return points


def _content(resume: Resume, fixes: list[str]) -> int:
    bullets = _bullets(resume.text)
    total = max(len(bullets), 1)
    strong = sum(1 for b in bullets if b.split() and b.split()[0].lower().strip(",.") in VERBS)
    measured = sum(1 for b in bullets if re.search(r"\d", b))
    # Full marks when 80% of bullets open with a verb and half carry a number.
    points = round(6 * min(strong / total / 0.8, 1)) + round(6 * min(measured / total / 0.5, 1))
    if strong / total < 0.8:
        fixes.append("Start each bullet with an action verb such as Built or Reduced.")
    if measured / total < 0.5:
        fixes.append("Put numbers in more bullets: how much, how many, how fast.")
    words = len(resume.text.split())
    if 200 <= words <= 900:
        points += 3
    else:
        fixes.append(f"Aim for one full page. This resume has {words} words.")
    return points


def score(resume: Resume, description: str, experience: str) -> Result:
    wanted = keywords.find(description)
    have = set(keywords.find(resume.text))
    evidenced = have | set(keywords.find(experience))
    matched = [k for k in wanted if k in have]
    missing = [k for k in wanted if k not in have]
    fixes: list[str] = []
    formatting = _formatting(resume, fixes)
    content = _content(resume, fixes)
    result = Result(
        formatting=Part(score=formatting, max=25),
        content=Part(score=content, max=15),
        matched=matched,
        missing=missing,
        evidenced=[k for k in wanted if k in evidenced],
        fixes=fixes,
    )
    if not wanted:
        result.reason = "The description names no skills this can check."
        return result
    words = round(60 * len(matched) / len(wanted))
    result.keywords = Part(score=words, max=60)
    result.score = words + formatting + content
    return result
