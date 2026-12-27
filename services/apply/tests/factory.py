"""Made up applicants for tests."""

import base64
from typing import Any

from apply.models import ApplyRequest

FIELDS = {
    "firstName": "Sam",
    "lastName": "Example",
    "email": "sam@example.com",
    "phone": "+15550100",
    "location": "Springfield, IL, USA",
    "linkedin": "https://linkedin.com/in/sam-example",
    "authorizedUS": "Yes",
    "sponsorship": "No",
    "gender": "Male",
    "ethnicity": "East Asian",
    "veteran": "No",
    "disability": "No",
}
URL = "https://jobs.lever.co/acme/abc"


def request(
    fields: dict[str, str] | None = None,
    url: str = URL,
    pay: str = "",
    answers: list[tuple[str, str]] | None = None,
    score: int | None = 90,
    **settings: Any,  # noqa: ANN401
) -> ApplyRequest:
    return ApplyRequest.model_validate(
        {
            "job": {"url": url, "company": "Acme", "title": "Intern", "pay": pay},
            "profile": {
                "fields": FIELDS if fields is None else fields,
                "education": [{"school": "State University", "degree": "BS", "end": "May 2028"}],
                "experience": [{"company": "Initech", "title": "Intern"}],
            },
            "answers": [{"question": q, "answer": a} for q, a in answers or []],
            "resume": {"filename": "sam.pdf", "data": base64.b64encode(b"%PDF-1.4").decode()},
            "settings": settings,
            "score": score,
        }
    )
