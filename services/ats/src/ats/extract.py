"""The text of a resume, and what about its layout trips up resume parsers."""

import io
import re
import zipfile
from dataclasses import dataclass
from xml.etree import ElementTree

from pypdf import PdfReader
from pypdf.errors import PyPdfError

MAX_PAGES = 10
MAX_XML = 20 * 1024 * 1024  # bytes, a docx is a zip and could unpack to anything
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class Unreadable(Exception):
    """The message is shown to the person whose resume it is."""


@dataclass(frozen=True)
class Resume:
    text: str
    images: bool = False
    tables: bool = False
    columns: bool = False


def _two_columns(layout: str) -> bool:
    """Many lines with a lot of text on both sides of a wide gap. A right aligned date is short,
    so it does not count."""
    lines = [line.strip() for line in layout.splitlines() if line.strip()]
    split = [line for line in lines if re.search(r"\S.{20,}?\s{4,}.{25,}", line)]
    return len(lines) >= 10 and len(split) / len(lines) > 0.2


def _pdf(data: bytes) -> Resume:
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = reader.pages[:MAX_PAGES]
        text = "\n".join(page.extract_text() for page in pages)
        layout = "\n".join(page.extract_text(extraction_mode="layout") for page in pages)
        images = any(len(page.images) > 0 for page in pages)
    except (PyPdfError, ValueError, KeyError, TypeError, OSError) as error:
        raise Unreadable("This PDF cannot be read. Export it again as a text PDF.") from error
    return Resume(text, images=images, columns=_two_columns(layout))


def _docx(data: bytes) -> Resume:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > MAX_XML:
                raise Unreadable("This Word file is too large to read.")
            xml = archive.read(info)
            images = any(name.startswith("word/media/") for name in archive.namelist())
        if b"<!DOCTYPE" in xml:
            raise Unreadable("This Word file cannot be read.")
        root = ElementTree.fromstring(xml)
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as error:
        raise Unreadable("This Word file cannot be read.") from error
    paragraphs = ["".join(t.text or "" for t in p.iter(W + "t")) for p in root.iter(W + "p")]
    columns = any(int(c.get(W + "num", "1")) > 1 for c in root.iter(W + "cols"))
    return Resume(
        "\n".join(paragraphs),
        images=images,
        tables=root.find(f".//{W}tbl") is not None,
        columns=columns,
    )


def read(filename: str, data: bytes) -> Resume:
    kind = filename.rsplit(".", 1)[-1].lower()
    if kind == "pdf":
        resume = _pdf(data)
    elif kind == "docx":
        resume = _docx(data)
    else:
        raise Unreadable("Only PDF and .docx resumes can be scored.")
    if len(resume.text.split()) < 30:
        raise Unreadable("No selectable text found. Export your resume as a text PDF.")
    return resume
