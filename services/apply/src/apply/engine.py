"""Fills one form. It types, chooses options and attaches files. It never presses Enter and never
clicks a button that submits."""

import contextlib
import re
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from functools import partial
from importlib.resources import files
from typing import Any

from playwright.async_api import Error, Locator, Page, Response

from apply.answers import Question, Resolution, choose, resolve
from apply.models import ApplyRequest, FormField, Upload
from apply.sites import Site, Step

SCAN = files("apply").joinpath("scan.js").read_text(encoding="utf-8")
# While filling, nothing may submit the form, whatever a widget does in response to typing.
# A script calling form.submit() fires no submit event, so that is held back too.
GUARD = """() => { window.__internlyGuard = (e) => { e.preventDefault(); e.stopPropagation(); };
  document.addEventListener("submit", window.__internlyGuard, true);
  window.__internlySubmit = HTMLFormElement.prototype.submit;
  HTMLFormElement.prototype.submit = () => {}; }"""
UNGUARD = """() => { document.removeEventListener("submit", window.__internlyGuard, true);
  if (window.__internlySubmit) HTMLFormElement.prototype.submit = window.__internlySubmit; }"""
# A drawn radio or checkbox may say it is checked only on the element around the real one.
CHECKED = """e => e.checked ||
  e.closest("[role=radio], [role=checkbox]")?.getAttribute("aria-checked") === "true" """
WAIT = 4000  # milliseconds for a list of options to appear
PRESS = 1500  # milliseconds before a control is taken to be covered
UPLOAD_WAIT = 10_000  # milliseconds for a page to show the file it was given
SETTLED = 300  # milliseconds
CHECKED_WAIT = 3000  # milliseconds for a framework to check what was clicked
BUTTON = 'button[jv-add-attachment][attachment-label="{}"]'
MENU_FILE = '.jv-add-attachment:visible label:has-text("File")'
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
    section: str = ""

    @property
    def question(self) -> Question:
        options = tuple(o["text"] for o in self.options)
        return Question(self.label, self.kind, options, self.required, self.section, self.hint)

    @property
    def selector(self) -> str:
        return f'[data-internly="{self.key}"]'


async def scan(page: Page, root: str = "") -> list[Control]:
    found: list[dict[str, Any]] = await page.evaluate(SCAN, root)
    return [Control(**item) for item in found]


def _payload(upload: Upload) -> Any:  # noqa: ANN401
    kind = upload.filename.rsplit(".", 1)[-1].lower()
    return {
        "name": upload.filename,
        "mimeType": MIME.get(kind, "application/octet-stream"),
        "buffer": upload.data,
    }


def _wanted(request: ApplyRequest, cover: bool, required: bool) -> Upload | None:
    if not cover:
        return request.resume
    wanted = request.settings.coverLetter
    use = wanted == "always" or (wanted == "required" and required)
    return request.coverLetter if use else None


async def _shown(page: Page, site: Site, name: str) -> bool:
    """A file counts as attached once the page shows it, where the site has a way to."""
    if not site.uploaded:
        return True
    try:
        await page.wait_for_function(site.uploaded, arg=name, timeout=UPLOAD_WAIT)
    except Error:
        return False
    return True


async def _attached(page: Page, site: Site, name: str, give: Callable[[], Awaitable[bool]]) -> bool:
    """Gives the page a file. Where it is sent off at once, the name showing is not enough: the
    upload has to be answered, and the name still be there afterwards."""
    try:
        if not site.upload_url:
            return await give() and await _shown(page, site, name)

        def upload(response: Response) -> bool:
            sent = response.request.method == "POST"
            return sent and re.search(site.upload_url, response.url) is not None

        async with page.expect_response(upload, timeout=UPLOAD_WAIT) as answered:
            if not await give():
                raise Error("no file was chosen")
        response = await answered.value
        if not response.ok:
            return False
        if site.upload_ok and (await response.json()).get(site.upload_ok) != 200:
            return False
        await page.wait_for_timeout(SETTLED)  # for the page to act on the reply
    except (Error, ValueError):
        return False
    return await _shown(page, site, name)


def _left(result: FormField) -> None:
    """A file that did not get there is yours to attach. It is not an unanswered question."""
    result.state, result.value, result.source, result.required = "skipped", "", "", True


async def _choose_file(page: Page, label: str, upload: Upload) -> bool:
    try:
        await page.locator(BUTTON.format(label)).click(timeout=WAIT)
        async with page.expect_file_chooser(timeout=WAIT) as chooser:
            await page.locator(MENU_FILE).click(timeout=WAIT)
        await (await chooser.value).set_files(_payload(upload))
    except Error:
        return False
    return True


async def _attach_by_button(page: Page, request: ApplyRequest, site: Site) -> list[FormField]:
    fields = []
    for label, cover in (("Resume", False), ("Cover Letter", True)):
        if not await page.locator(BUTTON.format(label)).count():
            continue
        upload = _wanted(request, cover, required=False)
        if upload is None:
            continue
        result = FormField(label=label, required=not cover)
        give = partial(_choose_file, page, label, upload)
        if await _attached(page, site, upload.filename, give):
            result.value, result.state, result.source = upload.filename, "filled", "file"
        else:
            _left(result)
        fields.append(result)
    return fields


async def _set_file(page: Page, selector: str, upload: Upload) -> bool:
    await page.locator(selector).set_input_files(_payload(upload))
    return True


async def _there(page: Page, step: Step, control: Control, cover: bool) -> bool:
    """Whether the page itself shows a file for this control."""
    if control.value:
        return True
    if cover or not step.has_file:
        return False
    return await page.locator(step.has_file).filter(visible=True).count() > 0


@dataclass
class Press:
    """One press of Fill this page. Only what is empty is filled."""

    step: Step
    files: dict[str, bool]  # given to this step, never twice: whether each one arrived
    check: Callable[[], Awaitable[None]]  # raises once this is no longer that page


async def _attach(
    page: Page,
    request: ApplyRequest,
    settle: float,
    site: Site,
    dry_run: bool,
    press: Press | None = None,
) -> list[FormField]:
    """Files go first: sites read a resume and overwrite fields, which the answers then correct."""
    if site.buttons and not press:
        fields = await _attach_by_button(page, request, site)
        await page.wait_for_timeout(settle * 1000)
        return fields
    fields = []
    controls = await scan(page, site.root)
    for control in controls:
        if control.kind != "file":
            continue
        hint = control.hint.lower()
        cover = "cover" in hint
        wanted = cover or "resume" in hint or "cv" in hint.split()
        upload = _wanted(request, cover, control.required) if wanted else None
        result = FormField(label=control.label, required=control.required)
        if upload and press:
            await press.check()
            arrived = press.files.get(control.label)
            # After a failure nothing on the page is believed: an error may quote the name, and
            # the box may keep a file that never arrived.
            there = arrived is not False and (
                await _there(page, press.step, control, cover)
                or await page.get_by_text(upload.filename).filter(visible=True).count() > 0
            )
            if there:
                result.value, result.state, result.source = "Already attached", "filled", "site"
            elif arrived is not None:  # given once, never twice, and not to be seen now
                _left(result)
            if there or arrived is not None:
                fields.append(result)
                continue
        if upload and dry_run and not site.dry_attach:
            result.label += " (not attached in a dry run)"
            _left(result)
        elif upload:
            give = partial(_set_file, page, control.selector, upload)
            if press:
                press.files[control.label] = False  # until it is seen to have arrived
            if await _attached(page, site, upload.filename, give):
                result.value, result.state, result.source = upload.filename, "filled", "file"
                if press:
                    press.files[control.label] = True
            else:
                _left(result)  # or it waits behind a notice to agree to
        elif not control.required:
            result.state = "skipped"
        fields.append(result)
    if any(result.state == "filled" for result in fields):
        await page.wait_for_timeout(settle * 1000)
    # Two inputs for one resume are one question.
    once: dict[str, FormField] = {}
    for result in fields:
        key = result.label.rstrip("*✱ ")
        if key not in once or result.state == "filled":
            once[key] = result
    return list(once.values())


async def _press(target: Locator) -> None:
    """Clicks. Under a welcome or cookie notice, which is left for you, the click is sent to the
    control itself."""
    try:
        await target.click(timeout=PRESS)
    except Error:
        await target.dispatch_event("click")


async def _options(page: Page, box: Locator) -> list[tuple[str, Locator]]:
    with contextlib.suppress(Error):
        await page.locator("[role=option]:visible").first.wait_for(timeout=WAIT)
    owned = await box.get_attribute("aria-controls")
    listed = page.locator(f'[id="{owned}"] [role=option]:visible') if owned else None
    if listed is None or not await listed.count():
        listed = page.locator("[role=option]:visible")
    return [((await o.inner_text()).strip(), o) for o in await listed.all()]


async def _combobox(page: Page, control: Control, value: str) -> bool:
    box = page.locator(control.selector)
    try:
        await box.click(timeout=PRESS)
    except Error:  # covered: an arrow key opens a list too, and never submits
        await box.focus()
        await box.press("ArrowDown")
    options = await _options(page, box)
    picked = choose(value, [text for text, _ in options])
    if picked is None:
        # A long or remote list: narrow it. The value is set rather than typed, because a key
        # would go to whatever has the focus, and a space presses a button.
        await box.fill(value.split(",")[0][:40])
        await page.wait_for_timeout(600)
        options = await _options(page, box)
        texts = [text for text, _ in options]
        picked = choose(value, texts)
        # For a place, "Springfield" may be offered as "Springfield, Illinois, United States".
        if picked is None and "," in value:
            city = value.split(",")[0]
            picked = next((t for t in texts if t.startswith(city + ",")), None)
    for text, option in options:
        if text == picked:
            await _press(option)
            return True
    await box.fill("")
    await box.press("Escape")
    await box.blur()
    return False


# The list a button has opened, once it has something in it.
FILLED_LIST = """e => document.getElementById(e.getAttribute("aria-controls"))
  ?.querySelector("[role=option]") """


async def _listbox(page: Page, control: Control, value: str) -> bool:
    """A list opened by a button that does not submit."""
    button = page.locator(control.selector)
    await _press(button)
    with contextlib.suppress(Error):
        await page.wait_for_function(FILLED_LIST, arg=await button.element_handle(), timeout=WAIT)
    options = await _options(page, button)
    picked = choose(value, [text for text, _ in options])
    for text, option in options:
        if text == picked:
            await _press(option)
            return True
    await button.press("Escape")
    return False


async def _choose(page: Page, option: Locator) -> bool | None:
    """Checks a radio or checkbox with one click, which only ever lands on it. None when the
    page has not shown it as checked."""
    if await option.evaluate(CHECKED):
        return True
    await _press(option)  # hidden or covered ones are sent the click
    try:
        await page.wait_for_function(
            CHECKED, arg=await option.element_handle(), timeout=CHECKED_WAIT
        )
    except Error:
        return None
    return True


async def _apply(page: Page, control: Control, value: str) -> bool | None:
    target = page.locator(control.selector)
    if control.kind in ("text", "textarea"):
        await target.fill(value, timeout=WAIT)
        return True
    if control.kind == "combobox":
        return await _combobox(page, control, value)
    if control.kind == "listbox":
        return await _listbox(page, control, value)
    picked = choose(value, [o["text"] for o in control.options])
    if picked is None:
        return False
    if control.kind == "select":
        await target.select_option(label=picked, force=True)  # no pointer is involved
        return True
    key = next(o["key"] for o in control.options if o["text"] == picked)
    option = page.locator(f'[data-internly="{key}"]')
    if control.kind == "yesno":
        await _press(option)
        return True
    return await _choose(page, option)


async def _current(page: Page, control: Control, root: str, read: bool = False) -> Control:
    """The control as it is now: a page that redraws itself loses the mark it was found by.
    `read` reads its value again too, so that nothing written meanwhile is filled over."""
    marked = await page.locator(control.selector).count()
    if marked and not read:
        return control
    now = await scan(page, root)
    same = [c for c in now if c.key == control.key] if marked else []
    same = same or [c for c in now if (c.label, c.kind) == (control.label, control.kind)]
    return same[0] if len(same) == 1 else control


async def fill(
    page: Page,
    request: ApplyRequest,
    site: Site,
    settle: float = 2.5,
    dry_run: bool = False,
    press: Press | None = None,
) -> list[FormField]:
    await page.evaluate(GUARD)
    try:
        early = []
        if not site.files_last:
            early = await _attach(page, request, settle, site, dry_run, press)
        done: list[tuple[Control, FormField]] = []
        for control in await scan(page, site.root):
            if control.kind == "file":
                continue
            found = resolve(control.question, request)
            result = FormField(
                label=control.label,
                required=control.required,
                free_text=control.kind == "textarea",
            )
            done.append((control, result))
            if press:
                await press.check()
            live = await _current(page, control, site.root, read=press is not None)
            await _answer(page, request, live, found, result, press)
            if found.value is not None:
                again = await _current(page, live, site.root)
                if again.key != live.key and not again.value.strip():  # redrawn as it was filled
                    result.state, result.value = "unknown", ""
                    await _answer(page, request, again, found, result, press)
        late = []
        if site.files_last:  # after the answers: the notice it opens covers the form
            late = await _attach(page, request, settle, site, dry_run, press)
        # A page may take a file back after listing it.
        for result in early:
            if result.source == "file" and site.upload_url:
                if not await page.evaluate(site.uploaded, result.value):
                    _left(result)
                    if press:
                        press.files[result.label] = False
        # Read everything back: what the form shows is what counts.
        now = await scan(page, site.root)
        keys = {c.key: c.value for c in now}
        labels = Counter(c.label for c in now)
        named = {c.label: c.value for c in now if labels[c.label] == 1}
        for control, result in done:
            # A field that cannot be found again is left as it was.
            value = keys.get(control.key, named.get(result.label))
            ours = result.state == "filled" and result.source != "site"
            if ours and value is not None and not value.strip():
                result.state, result.value = "unknown", ""
        later = []
        if site.next_page and await page.locator(site.next_page).filter(visible=True).count():
            later = [FormField(label="Questions on the next page", state="skipped", required=True)]
        return early + late + [result for _, result in done] + later
    finally:
        await page.evaluate(UNGUARD)


async def _answer(
    page: Page,
    request: ApplyRequest,
    control: Control,
    found: Resolution,
    result: FormField,
    press: Press | None,
) -> None:
    prefilled = control.value.strip() != ""
    if press and control.kind in ("radio", "checkbox", "checkboxes"):
        for option in control.options:  # a checked one counts, whatever it is called
            box = page.locator(f'[data-internly="{option["key"]}"]')
            prefilled = prefilled or await box.evaluate(CHECKED)
    replace = press is None and request.settings.replacePrefill
    if prefilled and (found.value is None or not replace):
        result.state, result.value, result.source = "filled", control.value or "Chosen", "site"
    elif found.never:
        result.state = "skipped"
    elif found.value is not None:
        try:
            ok = await _apply(page, control, found.value)
        except Error:  # a widget that will not take it is left for you
            ok = False
        if ok:
            result.state, result.value, result.source = "filled", found.value, found.source
        elif ok is None:  # clicked, and it may yet show: neither unanswered nor to be learned
            result.state = "skipped"
