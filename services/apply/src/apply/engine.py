"""Fills one form. It types, chooses options and attaches files. It never presses Enter and never
clicks a button that submits."""

import contextlib
from dataclasses import dataclass, field
from importlib.resources import files
from typing import Any

from playwright.async_api import Error, Locator, Page

from apply.answers import Question, Resolution, choose, resolve
from apply.models import ApplyRequest, FormField, Upload

SCAN = files("apply").joinpath("scan.js").read_text(encoding="utf-8")
# While filling, nothing may submit the form, whatever a widget does in response to typing.
GUARD = """() => { window.__internlyGuard = (e) => { e.preventDefault(); e.stopPropagation(); };
  document.addEventListener("submit", window.__internlyGuard, true); }"""
UNGUARD = """() => document.removeEventListener("submit", window.__internlyGuard, true)"""
WAIT = 4000  # milliseconds for a list of options to appear
MIME = {
    "pdf": "application/pdf",
    "doc": "application/msword",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


@dataclass
class Control:
    key: str
    kind: str
    label: str
    required: bool
    value: str
    options: list[dict[str, str]] = field(default_factory=list)
    hint: str = ""

    @property
    def selector(self) -> str:
        return f'[data-internly="{self.key}"]'


async def scan(page: Page) -> list[Control]:
    found: list[dict[str, Any]] = await page.evaluate(SCAN)
    return [Control(**item) for item in found]


def _payload(upload: Upload) -> Any:  # noqa: ANN401
    kind = upload.filename.rsplit(".", 1)[-1].lower()
    return {
        "name": upload.filename,
        "mimeType": MIME.get(kind, "application/octet-stream"),
        "buffer": upload.data,
    }


async def _attach(page: Page, request: ApplyRequest, settle: float) -> list[FormField]:
    """Files go first: sites read a resume and overwrite fields, which the answers then correct."""
    fields = []
    attached = False
    for control in await scan(page):
        if control.kind != "file":
            continue
        hint = control.hint.lower()
        cover = "cover" in hint
        if cover:
            wanted = request.settings.coverLetter
            use = wanted == "always" or (wanted == "required" and control.required)
            upload = request.coverLetter if use else None
        else:
            upload = request.resume if "resume" in hint or "cv" in hint.split() else None
        result = FormField(label=control.label, required=control.required)
        if upload:
            await page.locator(control.selector).set_input_files(_payload(upload))
            result.value, result.state, result.source = upload.filename, "filled", "file"
            attached = True
        elif not control.required:
            result.state = "skipped"
        fields.append(result)
    if attached:
        await page.wait_for_timeout(settle * 1000)
    return fields


async def _options(page: Page) -> list[tuple[str, Locator]]:
    listed = page.locator("[role=option]:visible")
    with contextlib.suppress(Error):
        await listed.first.wait_for(timeout=WAIT)
    return [((await o.inner_text()).strip(), o) for o in await listed.all()]


async def _combobox(page: Page, control: Control, value: str) -> bool:
    box = page.locator(control.selector)
    await box.click()
    options = await _options(page)
    picked = choose(value, [text for text, _ in options])
    if picked is None:
        # A long or remote list: type to narrow it. Typing never submits, Enter would.
        await box.press_sequentially(value.split(",")[0][:40], delay=20)
        await page.wait_for_timeout(600)
        options = await _options(page)
        texts = [text for text, _ in options]
        picked = choose(value, texts)
        # For a place, "Springfield" may be offered as "Springfield, Illinois, United States".
        if picked is None and "," in value:
            city = value.split(",")[0]
            picked = next((t for t in texts if t.startswith(city + ",")), None)
    for text, option in options:
        if text == picked:
            await option.click()
            return True
    await box.fill("")
    await box.blur()
    return False


async def _apply(page: Page, control: Control, value: str) -> bool:
    target = page.locator(control.selector)
    if control.kind in ("text", "textarea"):
        await target.fill(value)
        return True
    if control.kind == "combobox":
        return await _combobox(page, control, value)
    picked = choose(value, [o["text"] for o in control.options])
    if picked is None:
        return False
    if control.kind == "select":
        await target.select_option(label=picked, force=True)
        return True
    key = next(o["key"] for o in control.options if o["text"] == picked)
    option = page.locator(f'[data-internly="{key}"]')
    if control.kind == "yesno":
        await option.click()
    else:  # radio and checkbox inputs are often hidden behind drawn ones
        await option.check(force=True)
    return True


async def fill(page: Page, request: ApplyRequest, settle: float = 2.5) -> list[FormField]:
    await page.evaluate(GUARD)
    try:
        fields = await _attach(page, request, settle)
        done: dict[str, FormField] = {}
        for control in await scan(page):
            if control.kind == "file":
                continue
            question = Question(
                control.label,
                control.kind,
                tuple(o["text"] for o in control.options),
                control.required,
            )
            found = resolve(question, request)
            result = FormField(
                label=control.label,
                required=control.required,
                free_text=control.kind == "textarea",
            )
            done[control.key] = result
            await _answer(page, request, control, found, result)
        # Read everything back: what the form shows is what counts.
        now = {c.key: c.value for c in await scan(page)}
        for key, result in done.items():
            if result.state == "filled" and not now.get(key, "").strip():
                result.state, result.value = "unknown", ""
        return fields + list(done.values())
    finally:
        await page.evaluate(UNGUARD)


async def _answer(
    page: Page,
    request: ApplyRequest,
    control: Control,
    found: Resolution,
    result: FormField,
) -> None:
    prefilled = control.value.strip() != ""
    if prefilled and (found.value is None or not request.settings.replacePrefill):
        result.state, result.value, result.source = "filled", control.value, "site"
    elif found.never:
        result.state = "skipped"
    elif found.value is not None:
        try:
            ok = await _apply(page, control, found.value)
        except Error:  # a widget that will not take it is left for you
            ok = False
        if ok:
            result.state, result.value, result.source = "filled", found.value, found.source
