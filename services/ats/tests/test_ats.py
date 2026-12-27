import base64
import io
import json
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ats import extract, keywords, schema
from ats.app import create_app
from ats.models import Result

CONTRACT = Path(__file__).parents[1] / "contract"

GOOD = [
    "Sam Example",
    "Education",
    "State University, Bachelor of Science in Computer Science, expected May 2028",
    "Experience",
    "Software Engineer Intern, Acme, Jun 2026 to Oct 2026",
    "• Built a REST API in Python that served 2000 requests per second for 40 teams",
    "• Reduced deploy time by 60% after moving the service to Docker and AWS",
    "• Migrated 12 services from MongoDB to PostgreSQL with no downtime at all",
    "• Designed a rate limiter in Go, cutting 97% of retry storms across 5 systems",
    "• Led 5 engineers through a rollout that finished 3 weeks ahead of the plan",
    "Skills",
    "Python, Go, SQL, Redis, Kafka",
    *["• Shipped one more feature that saved 10 hours a week for the support group"] * 8,
]
JOB = "We need Python, Kubernetes and PostgreSQL experience. Go is a plus, as are REST APIs."


def pdf(lines: list[str]) -> bytes:
    """The smallest PDF with real, selectable text."""

    def literal(line: str) -> bytes:
        text = line.encode("cp1252")
        return text.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")

    stream = b"BT /F1 10 Tf 12 TL 40 800 Td\n"
    stream += b"".join(b"(" + literal(line) + b") Tj T*\n" for line in lines) + b"ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1)
    out += b"startxref\n%d\n%%%%EOF\n" % start
    return bytes(out)


def docx(lines: list[str], extra: str = "") -> bytes:
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in lines)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        xml = f'<w:document xmlns:w="{ns}"><w:body>{body}{extra}</w:body></w:document>'
        archive.writestr("word/document.xml", xml)
    return out.getvalue()


def ask(data: bytes, name: str = "cv.pdf", job: str = JOB, experience: str = "") -> Result:
    body = {
        "filename": name,
        "resume": base64.b64encode(data).decode(),
        "description": job,
        "experience": experience,
    }
    response = TestClient(create_app()).post("/v1/score", json=body)
    assert response.status_code == 200, response.text
    return Result.model_validate(response.json())


@pytest.mark.parametrize("make,name", [(pdf, "cv.pdf"), (docx, "cv.docx")])
def test_a_good_resume_gets_keyword_formatting_and_content_points(make, name: str) -> None:  # type: ignore[no-untyped-def]
    result = ask(make(GOOD), name)
    assert result.matched == ["Python", "PostgreSQL", "Go", "REST"]
    assert result.missing == ["Kubernetes"]
    assert result.keywords and result.keywords.score == 48  # 4 of 5, of 60
    assert result.formatting and result.formatting.score == 25
    assert result.content and result.content.score == 15
    assert result.score == 88 and result.fixes == []


def test_experience_is_evidence_but_does_not_raise_the_score() -> None:
    result = ask(pdf(GOOD), experience="Ran our Kubernetes cluster")
    assert result.missing == ["Kubernetes"] and "Kubernetes" in result.evidenced
    assert result.score == 88


def test_weak_writing_and_missing_sections_are_reported() -> None:
    lines = ["Sam Example"] + ["I was responsible for many different things at the company"] * 6
    result = ask(pdf(lines))
    assert result.formatting and result.formatting.score == 16
    assert result.content and result.content.score == 0
    assert any("Experience" in fix for fix in result.fixes)
    assert any("action verb" in fix for fix in result.fixes)


def test_a_table_in_a_word_file_costs_layout_points() -> None:
    result = ask(docx(GOOD, "<w:tbl/>"), "cv.docx")
    assert result.formatting and result.formatting.score == 21
    assert "Use one column with no tables." in result.fixes


@pytest.mark.parametrize(
    "data,name,reason",
    [
        (b"not a pdf", "cv.pdf", "cannot be read"),
        (b"not a zip", "cv.docx", "cannot be read"),
        (pdf(["Sam"]), "cv.pdf", "No selectable text"),
        (b"x", "cv.doc", "Only PDF"),
    ],
)
def test_what_cannot_be_read_has_a_reason_and_no_score(data: bytes, name: str, reason: str) -> None:
    result = ask(data, name)
    assert result.score is None and reason in result.reason


@pytest.mark.parametrize("job", ["", "  \n", "A great place for curious people."])
def test_no_description_or_no_skills_in_it_means_no_score(job: str) -> None:
    result = ask(pdf(GOOD), job=job)
    assert result.score is None and result.reason


def test_a_word_file_with_entities_is_refused() -> None:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("word/document.xml", '<!DOCTYPE a [<!ENTITY b "c">]><a>&b;</a>')
    with pytest.raises(extract.Unreadable):
        extract.read("cv.docx", out.getvalue())


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Java and JavaScript", ["Java", "JavaScript"]),
        ("We write C++ and C#.", ["C++", "C#"]),
        ("Go to our site. R&D team. A C grade.", []),
        ("Languages: C, Go, R, SQL", ["C", "Go", "R", "SQL"]),
        ("Golang services on k8s", ["Go", "Kubernetes"]),
        ("Experience in Python and Go. Rust or C is a plus", ["Python", "Go", "Rust", "C"]),
        ("Go and see. Or go with us.", []),
        ("We use Node.js.", ["Node.js"]),
        ("a swift response, we excel", []),
        ("machine-learning and Machine Learning", ["Machine learning"]),
    ],
)
def test_skills_are_whole_words(text: str, expected: list[str]) -> None:
    assert keywords.find(text) == expected


def test_every_line_of_the_skill_list_compiles_and_no_name_repeats() -> None:
    names = [skill.name.lower() for skill in keywords.lexicon()]
    assert len(names) == len(set(names)) > 200


def test_the_committed_contract_matches_the_models() -> None:
    for name, text in schema.schemas().items():
        assert (CONTRACT / name).read_text(encoding="utf-8") == text, "run python -m ats.schema"
    Result.model_validate(json.loads((CONTRACT / "result.sample.json").read_text()))


def test_the_launcher_serves_only_with_the_token() -> None:
    token = "t" * 43
    process = subprocess.Popen(
        [sys.executable, "-B", "-I", "-m", "ats.serve"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    assert process.stdin and process.stdout
    try:
        process.stdin.write(token + "\n")
        process.stdin.flush()
        port = json.loads(process.stdout.readline())["port"]
        request = urllib.request.Request(f"http://127.0.0.1:{port}/v1/health")
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(request, timeout=5)
        request.add_header("Authorization", f"Bearer {token}")
        assert urllib.request.urlopen(request, timeout=5).status == 200
        process.stdin.close()
        assert process.wait(timeout=5) == 0
    finally:
        process.kill()
        process.stdout.close()
