"""Which known skills a text mentions."""

import re
from dataclasses import dataclass
from functools import cache
from importlib.resources import files

# A term is not found inside a longer word, nor inside C++, C#, Node.js or R&D.
BEFORE = r"(?<![A-Za-z0-9+#&_])(?<![A-Za-z0-9]\.)"
AFTER = r"(?![A-Za-z0-9+#&_]|\.[A-Za-z0-9])"


@dataclass(frozen=True)
class Skill:
    name: str
    patterns: tuple[re.Pattern[str], ...]


def _pattern(spelling: str) -> re.Pattern[str]:
    flag = spelling[0] if spelling[0] in "=~" else ""
    word = re.escape(spelling[len(flag) :]).replace(r"\ ", r"[\s\-]+")
    body = BEFORE + word + AFTER
    if flag == "~":  # short names that are also ordinary words: only where a language fits
        before = (r"[,/(|•:]\s", r"[,/(|]", r"\bin ", r"\bwith ", r"\band ", r"\bor ")
        after = r"(?=\s*[,/)|]|\s+(?:and|or)\s+[A-Z]|\s+is a plus)"
        inside = "|".join(f"(?<={lead})" for lead in before)
        body = rf"(?:(?:{inside}){body}|{body}{after})"
    return re.compile(body, 0 if flag else re.IGNORECASE)


@cache
def lexicon() -> tuple[Skill, ...]:
    skills = []
    for line in files("ats").joinpath("skills.txt").read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("# "):
            continue
        spellings = line.split("|")
        name = spellings[0].lstrip("=~")
        skills.append(Skill(name, tuple(_pattern(s) for s in spellings)))
    return tuple(skills)


def find(text: str) -> list[str]:
    """The skills the text mentions, in the order it first mentions them."""
    found = []
    for skill in lexicon():
        starts = [m.start() for p in skill.patterns if (m := p.search(text))]
        if starts:
            found.append((min(starts), skill.name))
    return [name for _, name in sorted(found)]
