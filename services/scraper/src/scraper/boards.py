"""The default employer boards, one `platform:slug:Company` per line in boards.txt.

The list is the boards that ever produced a job. The pruned ones are in
docs/scraper-service/boards-pruned.txt. boards.txt was copied from `Scanner.defaults` in
Sources/Internly/Scanner.swift. The app's Settings screen edits its own list. Once the app uses the
service, the list is sent to the service and this file is only the first-run default.
"""

from importlib.resources import files


def _lines(name: str) -> list[str]:
    text = files("scraper").joinpath(name).read_text(encoding="utf-8")
    return [line.strip() for line in text.splitlines() if line.strip()]


def default_boards() -> list[str]:
    return _lines("boards.txt")


def former_boards() -> list[str]:
    """The list before it was pruned to the boards that produce something. A stored list that is
    still exactly this was never edited, so it moves to the new default."""
    return _lines("former_boards.txt")
