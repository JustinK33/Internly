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

Status: done.
See the [parity report](parity-report.md).

Work:
- Port Greenhouse, Lever and Ashby fetching from `Scanner.swift`.
  They share one module, `ats.py`, because the three platforms differ in only a few places.
- Port `Rules`, `String.canonical` and the posting date logic as pure Python modules.
- Pin the port to Swift with a golden corpus: Swift records its outputs for 404 inputs, and the Python tests assert the same ones.
- Test the adapters offline against an in-memory fake of the three sites.
- A run coordinator (6 boards at a time, 8 requests per host) and `POST /v1/runs`, `GET /v1/runs/{id}` and `GET /v1/jobs`, with results kept in memory.

Exit check: met.
On the 174 default boards both scanners found the same 74 postings with identical fields.
The one board that failed in the Swift run is explained in the report.

Not done here, on purpose: the Swift `Rules` and `Scanner` still exist and the app still uses them.
They are removed in Phase 4.

## Phase 3: store and scheduler

Status: done.

Work:
- SQLite store with a versioned schema, first-seen, last-seen and removed-at tracking, and per-board health.
  A failed or skipped board never marks jobs removed, and a scan is applied in one transaction.
- A scheduler that scans every 15 minutes (`SCRAPER_INTERVAL`, `0` turns it off), and at startup if the last good scan is stale.
- The board list is owned by the service: `GET` and `PUT /v1/sources`.
- `GET /v1/jobs?since=&includeRemoved=` for incremental sync, and run history that survives restarts.
- Run results report how many postings were new and removed, and whether it was the first scan, so the app can skip alerts on the first one.

Exit check: met.
Tests run two consecutive scans against a fake of the sites and show new, unchanged and removed postings, a failed board that removes nothing, and a returning posting that is revived.

## Phase 4: Swift client

Status: done, except deleting the Swift scanner, which moved to Phase 6b.

Work:
- A client in the app (`Service.swift`) that starts a scan, follows its progress, and reads the postings and which boards were read.
- A Settings toggle, off by default, and an address field that only accepts this Mac.
- When the service is on but not running, the app falls back to the built-in scanner and says so in the report line.
  When the service answers with an error, the app shows it and changes nothing.
- The Settings board list is sent to the service with `PUT /v1/sources`, and a refused list shows the lines that were refused.
- The app trusts the service's output and does not re-run rules.
- Postings are merged with the same code as before, so the app's own data (stage, path, hidden, first seen) is never overwritten.

Not done on purpose: deleting the built-in fetch path and the Swift `Rules`.
The built-in scanner stays as the fallback.
`Rules.category` and `Rules.categories` stay in any case, because Discover uses them for the role filter.

Exit check: met, see the verification notes in the commit history and `Scripts/service-e2e.sh`.
That script scans with the real service and the built-in scanner and compares the libraries they produce.

## Phase 5: reliability

Status: done.

Work:
- Retries with exponential backoff and full jitter, honoring `Retry-After` up to 30 seconds.
  Timeouts, connection errors, 429 and 500, 502, 503, 504 are retried.
  Other answers, including 404, are not.
- Requests to one host are spaced out (10 per second by default), and a host that answers 429 is slowed down for the rest of the run.
  A host that keeps failing gets one try per request until it answers again.
- A posting whose check could not be made (no answer, throttled, server error) is now "unknown", not "closed".
  The board is marked incomplete: the postings that were confirmed are stored, but nothing is marked removed and the board does not count as read.
  Before this, one failed request made a posting look removed until the next scan.
- A circuit breaker per board.
  After 3 failed or incomplete reads in a row the board is skipped for 15 minutes, then 30, 60 and so on up to 6 hours.
  One good read resets it.
  A forced run, or a run that names its boards, ignores it.
  The board stays on the list.
- Counters per host in `GET /v1/stats`, health per board in `GET /v1/sources`, and one summary line per run in the log.
- The database is upgraded from version 1 to 2 when the service starts.

Exit check: met.
Tests simulate 429, 5xx and timeouts (in memory and over a real local socket) and show backoff, the breaker opening and closing, and that a posting which could not be checked is never removed.
A live scan of all 174 boards read every board with no retries needed, and the e2e run found two real postings that the built-in scanner dropped after a one-off failure.

Cost: a full scan now takes about 47 seconds instead of about 27, because Greenhouse alone gets about 250 requests and the spacing puts a 25 second floor under it.
`SCRAPER_HOST_RPS` changes that.

## Phase 6: packaging and lifecycle

Status: done. See [packaging.md](packaging.md).

The app contains its own Python and the service, starts it on a random local port with a token, restarts it if it dies, and stops it when the app quits or dies.
It is on by default and the built-in scanner is the automatic fallback.
`Scripts/app-e2e.sh` proves the lifecycle on the real built app with scratch data.

## Phase 6b: delete the Swift scanner

Work:
- Delete the built-in fetch path (`Scanner.run`, `Scanner.board`, `Scanner.candidate`) and the Swift `Rules` that only it uses.
  Keep `Rules.category` and `Rules.categories` for the role filter, and move `Scanner.verify` (checked before opening an apply link) into the app.
  `Scripts/rules-golden.sh` and `Scripts/parity.sh` need the Swift code, so they go with it.
  The golden corpus stays as the frozen definition of the rules.
- Do this after the bundled service has been used for a while.

## Phase 6c: the Simplify list

Status: done.

See [architecture](architecture.md#the-simplify-list-and-the-one-week-rule) for what is kept and how the week works.

## Phase 7 (optional): consumer board tier

Work:
- Review each site's terms before writing code.
  Record the outcome in open questions.
- Adapt JobSpy's Indeed adapter first, LinkedIn later, behind the same `Source` interface.
- Proxy configuration, `curl_cffi` impersonation, long politeness delays.
- Isolate the tier so blocks and breaker trips never affect the ATS tier.
- Keep JobSpy's MIT copyright notice with any copied code.

Exit check: the board tier can be turned off with one setting and the ATS tier is unaffected when it fails.

## Phase 8 (optional): hosting and scale-out

Work:
- If hosting is ever chosen, swap SQLite for Postgres and add a queue, keeping adapter and schema contracts unchanged.

Exit check: decided when we get there, not now.
