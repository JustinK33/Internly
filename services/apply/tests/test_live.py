"""Real postings, made up data, nothing sent. Run it after a site changes its forms:

PYTEST_ARGS='-m live -s' LIVE_URLS='https://... https://...' Scripts/pytest.sh apply
"""

import asyncio
import os
from pathlib import Path

import pytest
from factory import FIELDS, request

from apply.browser import Chrome

URLS = os.environ.get("LIVE_URLS", "").split()


@pytest.mark.live
@pytest.mark.parametrize("url", URLS or [""])
def test_a_real_form_is_filled_and_nothing_is_sent(tmp_path: Path, url: str) -> None:
    if not url:
        pytest.skip("set LIVE_URLS to the postings to try")

    async def go() -> None:
        # dry_run blocks everything but GET once the form is up, so no file or answer leaves.
        browser = Chrome(tmp_path / "profile", headless=True, dry_run=True)
        try:
            filled = await browser.fill("r", request(url=url, fields=FIELDS))
        finally:
            await browser.shutdown()
        for field in filled.fields:
            need = "*" if field.required else " "
            print(f"  {field.state:8}{need} {field.label[:70]!r} = {field.value[:40]!r}")
        done = {f.label.lower() for f in filled.fields if f.state == "filled"}
        assert any("email" in label for label in done), "the email was not filled"
        assert any("resume" in label for label in done), "the resume was not attached"

    asyncio.run(go())
