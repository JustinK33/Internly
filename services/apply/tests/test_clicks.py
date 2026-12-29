"""Auto fill clicks only what it means to, and copes with pages that redraw themselves."""

import asyncio
from typing import Any

from factory import FIELDS, request
from playwright.async_api import Page, async_playwright

from apply import engine, sites
from apply.models import FormField


def fill(
    html: str,
    site: sites.Site = sites.LEVER,
    **change: Any,  # noqa: ANN401
) -> tuple[dict[str, FormField], dict[str, Any]]:
    async def go() -> tuple[list[FormField], dict[str, Any]]:
        async with async_playwright() as p:
            chrome = await p.chromium.launch(channel="chrome", headless=True)
            page: Page = await chrome.new_page()
            await page.set_content("<!DOCTYPE html><meta charset=utf-8>" + html)
            fields = await engine.fill(page, request(**change), site, 0.05)
            seen = await page.evaluate(
                "() => ({accepted: window.accepted || 0, clicks: window.clicks || 0,"
                " checked: [...document.querySelectorAll('input:checked')].map(e => e.id)})"
            )
            await chrome.close()
            return fields, seen

    fields, seen = asyncio.run(go())
    return {f.label: f for f in fields}, seen


BANNER = """
<style>.banner{position:fixed;inset:0;z-index:9}.banner button{width:100%;height:100%;opacity:.2}
input{width:16px;height:16px}</style>
<div class="banner"><button onclick="window.accepted = (window.accepted || 0) + 1">
Accept all cookies</button></div>
"""


def test_a_covered_control_is_reached_without_clicking_the_cover() -> None:
    fields, seen = fill(
        """<form>
<fieldset><legend>Will you now or in the future require sponsorship?</legend>
<label><input type="radio" name="s" id="y">Yes</label>
<label><input type="radio" name="s" id="n">No</label></fieldset>
<fieldset><legend>Race</legend><label><input type="checkbox" name="r" id="asian">Asian</label>
<label><input type="checkbox" name="r" id="white">White</label></fieldset>
<div class="_fieldEntry"><label class="question-title">Are you legally authorized to work in
the United States?</label><div class="yesno">
<button type="button" onclick="this.setAttribute('aria-pressed','true')">Yes</button>
<button type="button">No</button></div></div>
<label for="c">Gender</label><input id="c" role="combobox" aria-controls="l">
<ul id="l"></ul></form>
<script>
const box = document.getElementById("c");
box.onkeydown = box.onclick = (e) => {
  if (e.type === "keydown" && e.key !== "ArrowDown") return;
  document.getElementById("l").innerHTML = '<li role="option">Male</li>';
  document.querySelector("[role=option]").onclick = () => (box.value = "Male");
};
</script>"""
        + BANNER
    )
    assert seen["accepted"] == 0
    assert seen["checked"] == ["n", "asian"]
    assert [f.state for f in fields.values()] == ["filled"] * 4, fields


def test_a_covered_upload_menu_is_left_to_you() -> None:
    fields, seen = fill(
        """<form name="scopeData.applyForm">
<button type="button" jv-add-attachment attachment-label="Resume">Select</button></form>"""
        + BANNER,
        sites.JOBVITE,
    )
    assert seen["accepted"] == 0
    assert (fields["Resume"].state, fields["Resume"].required) == ("skipped", True)


def test_typing_never_reaches_a_button_that_took_the_focus() -> None:
    fields, seen = fill(
        """<form><label for="c">How did you hear about us?</label>
<input id="c" role="combobox"></form>
<button id="b" onclick="window.accepted = 1">Accept all</button>
<script>
document.getElementById("c").onfocus = () => setTimeout(() => document.getElementById("b").focus());
</script>""",
        heardFrom="a job board",
    )
    assert seen["accepted"] == 0


def test_a_slow_framework_radio_is_clicked_once() -> None:
    fields, seen = fill(
        """<form><fieldset><legend>Will you require sponsorship?</legend>
<label><input type="radio" name="s" id="y">Yes</label>
<label><input type="radio" name="s" id="n">No</label></fieldset></form>
<script>
for (const input of document.querySelectorAll("input")) input.onclick = (e) => {
  window.clicks = (window.clicks || 0) + 1;
  e.preventDefault();
  setTimeout(() => (input.checked = true), 800);
};
</script>"""
    )
    assert (seen["clicks"], seen["checked"]) == (1, ["n"])
    assert [f.state for f in fields.values()] == ["filled"]


def test_a_choice_marked_only_on_its_wrapper_is_read_as_checked() -> None:
    fields, seen = fill(
        """<form><fieldset role="radiogroup" aria-labelledby="q"><span id="q">Will you require
sponsorship?</span>
<div role="radio" aria-checked="false"><label><input type="radio" name="s" id="y">Yes</label></div>
<div role="radio" aria-checked="false"><label><input type="radio" name="s" id="n">No</label></div>
</fieldset></form>
<script>
for (const input of document.querySelectorAll("input")) input.onclick = (e) => {
  window.clicks = (window.clicks || 0) + 1;
  e.preventDefault();
  setTimeout(() => input.closest("[role=radio]").setAttribute("aria-checked", "true"), 800);
};
</script>"""
        + BANNER
    )
    assert (seen["clicks"], seen["accepted"], seen["checked"]) == (1, 0, [])
    assert [(f.state, f.value) for f in fields.values()] == [("filled", "No")]


def test_a_form_that_redraws_itself_is_still_read() -> None:
    fields, _ = fill(
        """<form><label for="a">First name</label><input id="a">
<label for="b">Last name</label><input id="b"></form>
<script>
let done;
document.forms[0].addEventListener("change", () => {
  if (done) return;
  done = true;
  for (const old of document.querySelectorAll("input")) {
    const fresh = old.cloneNode();
    fresh.removeAttribute("data-internly");
    fresh.value = old.value;
    old.replaceWith(fresh);
  }
});
</script>"""
    )
    assert {k: (v.state, v.value) for k, v in fields.items()} == {
        "First name": ("filled", FIELDS["firstName"]),
        "Last name": ("filled", FIELDS["lastName"]),
    }


def test_titles_leave_out_drawings_and_date_hints() -> None:
    fields, _ = fill(
        """<form>
<div class="_fieldEntry"><label class="question-title" for="q1">When can you begin?</label>
<div><input placeholder="Pick date..."></div></div>
<div><label for="n"><svg width="9" height="9"><title>SVGs not supported</title></svg>
Nickname</label><input id="n"></div></form>"""
    )
    assert list(fields) == ["When can you begin?", "Nickname"]
