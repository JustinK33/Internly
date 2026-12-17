# Open questions

Items that block or shape later phases.
Move an item to a decision record when it is settled.

## Packaging the Python sidecar

How do we ship an interpreter inside `Internly.app`?
Candidates are a uv-managed runtime, PyInstaller and Nuitka.
We need numbers for bundle size, cold start and memory, and a working signing and notarization story.
This needs a spike before Phase 6, and ideally earlier, because it is the main risk of choosing Python.

## Consumer job boards

Is scraping LinkedIn, Indeed and similar sites acceptable?
Their terms of service generally forbid it, and they block aggressively.
Decide whether the board tier is built at all, and review terms per site before Phase 7.

## Proxies for the board tier

JobSpy relies on rotating proxies once a site blocks you.
Where would proxies come from, who pays for them, and how are credentials stored without putting secrets in the repo?

## Rules port drift

Decided: the service runs the eligibility rules (option A, 2026-12-16).
The port is done and matched Swift on live data, see the [parity report](parity-report.md).
The golden corpus (`tests/fixtures/rules_golden.json`) is recorded from the Swift code, so it can only be regenerated while the Swift `Rules` exist.
Once Phase 4 deletes them, the corpus becomes the frozen definition of the rules, and changes to the rules are edits to the inputs and expected outputs on the Python side.
Open: should we add real postings from past scans to the corpus, so rule changes can be checked against what employers actually write?

## Scale targets

Decided: hundreds of boards (2026-12-17).
The default list has 174, and one scan takes about 27 seconds.
One asyncio process is enough at this size, so the worker pool in the architecture stays a later option.
Open: how fresh do results need to be?
The current plan is a scan about every 15 minutes.
Each scan costs 174 feed requests plus one page check per eligible posting.

## Loopback API auth

A random token passed at launch is the current idea.
Confirm that is enough for a service bound to `127.0.0.1`, and how the token is handed over (environment variable or stdin, not a file or command line argument).
Until then the app only talks to `127.0.0.1` or `localhost`, and sends no credentials, so the board list cannot be sent to another machine by a typo in Settings.

## Retention

Phase 3 keeps removed jobs forever and the last 50 runs.
That is cheap with SQLite at this size, but the database lives in the app's data folder and only grows.
Decide on a cleanup rule (for example, drop postings removed for more than a year) before shipping the app with the service.

## Source list ownership

Settings lets the user edit boards today.
When the service owns the list, who is the source of truth: the app's settings file or the service database?
The sketch in the architecture says the app pushes the list with `PUT /v1/sources`, which keeps one writer.
