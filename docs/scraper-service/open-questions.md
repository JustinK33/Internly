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

## Rules port risk

Decided: the service runs the eligibility rules (option A, 2026-12-16).
The remaining risk is that the Python port drifts from the Swift behavior.
The rules are regex-heavy, and Swift (ICU) and Python `re` differ on some syntax and on case folding.
Port the tests from `Tests/InternlyTests/Discovery.swift` first, and compare outputs on recorded real feeds before deleting the Swift copy.
Do we also want a regression corpus of real postings, with expected results, kept in the repo?

## Scale targets

"Scalable" needs numbers before we over-build.
How many boards do we expect to scan (tens, hundreds, thousands), and how fresh must results be?
These decide whether one asyncio process is enough or the worker pool in the architecture is needed early.

## Loopback API auth

A random token passed at launch is the current idea.
Confirm that is enough for a service bound to `127.0.0.1`, and how the token is handed over (environment variable or stdin, not a file or command line argument).

## Retention

How long do we keep removed jobs and their events?
Forever is cheap with SQLite, but it affects the size of the app's data folder.

## Source list ownership

Settings lets the user edit boards today.
When the service owns the list, who is the source of truth: the app's settings file or the service database?
The sketch in the architecture says the app pushes the list with `PUT /v1/sources`, which keeps one writer.
