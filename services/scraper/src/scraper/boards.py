"""The default employer boards, one `platform:slug:Company` per line in boards.txt.

boards.txt was copied from `Scanner.defaults` in Sources/Internly/Scanner.swift. The app's
Settings screen edits its own list. Once the app uses the service, the list is sent to the service
and this file is only the first-run default.
"""

from importlib.resources import files


def default_boards() -> list[str]:
    text = files("scraper").joinpath("boards.txt").read_text(encoding="utf-8")
    return [line.strip() for line in text.splitlines() if line.strip()]
