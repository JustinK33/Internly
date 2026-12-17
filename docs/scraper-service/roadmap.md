# Scraper service roadmap

Each phase ends with an exit check.
Do not start a phase until the previous exit check passes.
See [architecture](architecture.md) for the design these phases build.

## Phase 0: docs

Work: this directory.
Exit check: the decisions and open questions are written down and agreed.

## Phase 1: skeleton and contract

Work:
- Create `services/scraper/` with a Python project (pinned Python, lockfile, ruff, mypy strict, pytest).
- Add `GET /v1/health` and a stub `GET /v1/jobs`.
- Write down the posting fields of the app's `Job` (see [architecture](architecture.md)) as a JSON Schema in the repo, with identical field names.
- Add contract tests that validate API responses against the schema.
- Add a Swift test that decodes a sample service response into the real `Job` struct, so the two sides cannot drift.

Exit check: the service starts, answers `/v1/health`, and CI runs lint, types and tests.

## Phase 2: ATS adapters

Work:
- Port Greenhouse, Lever and Ashby fetching from `Scanner.swift` into `Source` adapters.
- Record real feed responses as fixtures and test the parsers against them offline.
- Port `String.canonical` and the posting date logic.
- Port `Rules` (category, term, salary, undergraduate, US) as a pure Python module.
- Port the rules tests from `Tests/InternlyTests/Discovery.swift` case for case, so the Python behavior is pinned to the Swift behavior.

Exit check: the ported rules pass every ported test, and for the boards in `Scanner.originalBoards`, the service returns the same set of jobs as the Swift scanner (compare by canonical URL, differences explained).

## Phase 3: store and scheduler

Work:
- SQLite schema and migrations.
- First-seen, last-seen and removed-at tracking. A failed fetch never marks jobs removed.
- Scheduler that repeats the scan about every 15 minutes.
- `POST /v1/runs`, `GET /v1/runs/{id}`, `GET /v1/sources`, `PUT /v1/sources`.

Exit check: two consecutive runs against a fixture server show new, unchanged and removed jobs correctly, including the failed-fetch case.

## Phase 4: Swift client

Work:
- Add a client in the app that reads jobs from the service.
- Gate it with a setting, and fall back to the built-in scanner when the service is unreachable.
- The app trusts the service's output and does not re-run rules.
- Once stable, delete the built-in fetch path and the Swift `Rules`, so one copy of the rules remains.

Exit check: Discover shows the same openings with the service on and off. UI is checked in the running app, not only through tests.

## Phase 5: reliability

Work:
- Retries with exponential backoff and jitter.
- Per-host rate limits and a global concurrency cap.
- Circuit breaker per source, with health surfaced in `/v1/sources`.
- Structured logs and counters.

Exit check: a test that simulates 429, 5xx and timeouts shows backoff, breaker open and recovery, with no data loss.

## Phase 6: packaging and lifecycle

Work:
- Decide the packaging approach (see open questions) and prove it with a spike first.
- Extend `build.sh` to place the sidecar in `Internly.app` and sign it.
- App launches the sidecar, waits for health, passes the token, and stops it on quit.

Exit check: a clean `./build.sh` produces an app that works on a Mac without a developer Python install.

## Phase 7 (optional): consumer board tier

Work:
- Review each site's terms before writing code. Record the outcome in open questions.
- Adapt JobSpy's Indeed adapter first, LinkedIn later, behind the same `Source` interface.
- Proxy configuration, `curl_cffi` impersonation, long politeness delays.
- Isolate the tier so blocks and breaker trips never affect the ATS tier.
- Keep JobSpy's MIT copyright notice with any copied code.

Exit check: the board tier can be turned off with one setting and the ATS tier is unaffected when it fails.

## Phase 8 (optional): hosting and scale-out

Work:
- If hosting is ever chosen, swap SQLite for Postgres and add a queue, keeping adapter and schema contracts unchanged.

Exit check: decided when we get there, not now.
