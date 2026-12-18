# Scraper service architecture

Status: proposed, not built.

## Goal

Move job fetching out of the Swift app into a separate process with a stable API.
The app keeps the UI, application tracking and Apple Mail matching.
The service owns fetching, eligibility rules, normalizing, deduplicating and remembering jobs.
It is designed as an independent backend that happens to run as a local sidecar first, so it can scale without a redesign.

## Today

`Sources/Internly/Scanner.swift` does all of this in the app.

- Fetches Greenhouse, Lever and Ashby JSON feeds with `URLSession` (`Scanner.fetch`).
- Filters with `Rules` (category, term, salary, undergraduate, US).
- Verifies a posting is still live (`Scanner.verify`).
- Reads the real posting date from JSON-LD (`Scanner.postingDate`).
- Deduplicates by canonical URL (`String.canonical` in `Models.swift`).
- Runs about every 15 minutes while the app is open.

Limits of this setup: scanning only runs while the app runs, adding a source means shipping an app update, and nothing remembers a job once the feed drops it.

## Target

```mermaid
flowchart LR
  App[Internly.app] -- HTTP on loopback --> API
  subgraph Sidecar[scraper service]
    API --> Store[(SQLite)]
    Sched[scheduler] --> Runner
    API --> Runner[run coordinator]
    Runner --> Limiter[per-host rate limiter and circuit breaker]
    Limiter --> Adapters[source adapters]
    Adapters --> Norm[normalizer]
    Norm --> Store
  end
  Adapters --> ATS[Greenhouse, Lever, Ashby]
  Adapters -.later.-> Boards[consumer job boards]
```

## Components

- API: small HTTP server bound to `127.0.0.1` on a random port.
  The app passes a random token on the service's standard input at launch and sends it on every request.
- Scheduler: replaces the app's 15 minute timer.
  Runs even when the UI is idle, but only while the sidecar is alive, which is while Internly runs.
- Source adapters: one per source, all implementing the same interface (below).
- Eligibility rules: a pure module ported from `Rules` (category, term, salary, undergraduate, US).
  It takes posting text and returns `session`, `pay`, `mode` or a rejection.
  Pure functions with no I/O, so they are easy to test and to run on any worker.
- Normalizer: converts each adapter's raw record into the app's `Job` posting fields, calling the rules module.
- Store: SQLite in WAL mode, owned by the service.
  The app reads through the API, never the file.
- Rate limiter and circuit breaker: a budget per host, backoff on 429 and 5xx, and a breaker that stops hitting a source that keeps failing.
- Observability: structured logs, per-source health (last success, last error, counts).

## Adapter interface

```python
class Source(Protocol):
    name: str
    async def fetch(self, board: BoardRef) -> FetchResult: ...

class FetchResult:
    jobs: list[RawJob]
    errors: list[str]
    warnings: list[str]
```

This keeps the idea from JobSpy that failures travel with results and never abort a run.
`BoardRef` is the same data as one line in Settings today, for example `greenhouse:figma:Figma`.

## Job schema: keep the app's shape

The app's `Job` struct in `Models.swift` is the schema.
We are not adopting JobSpy's `JobPost` or inventing a new one.
The service emits the posting half of `Job`, with the same field names, so the app decodes it with no mapping layer.

`Job` mixes two kinds of data.

| Posting data (the service owns it) | Application data (the app owns it) |
| --- | --- |
| `company`, `title`, `link`, `posting`, `req`, `source`, `location`, `mode`, `session`, `pay`, `details`, `opened`, `employerID`, `seen`, `checked` | `stage`, `applied`, `response`, `changed`, `statusChangedAt`, `path`, `hidden`, and the legacy `interviewed` and `priorStage` |

Rules for the contract:

- The service never sends or reads application data.
  Paths, stages and history stay in the app and in `Library`.
- Field names and meanings match `Job` exactly.
  `link` is the apply URL, `posting` is the posting page, `req` is the requisition id, `source` is the board line such as `greenhouse:figma:Figma`.
- `seen` is when the service first saw the posting.
  `checked` is when it last confirmed the posting is live.
- Service-only metadata that `Job` has no field for (for example a removed-at time) goes in a separate envelope next to the job, not inside it, so `Job` stays unchanged.
- Dedupe and merge stay in the app.
  `Job.same()` and `Library.merge()` remain the authority on whether two postings are one application.
  The service keeps its own canonical-URL key only to avoid storing duplicates.
- The API is versioned in the URL (`/v1/...`).
  The schema is written down in Phase 1 of the [roadmap](roadmap.md) as a copy of `Job`'s posting fields, with a test that decodes sample responses into the real Swift `Job`.

`session`, `pay` and `mode` are produced by `Rules` today, and the parser drops postings that fail them.
The service runs the rules (see below), so every posting it sends is already eligible and has these fields filled in.

## API sketch

- `GET /v1/health` - liveness and version.
- `GET /v1/jobs?since=...` - normalized jobs, with first-seen and removed state.
- `GET /v1/sources` - configured boards and their health.
- `PUT /v1/sources` - replace the board list (what Settings edits today).
- `POST /v1/runs` - trigger a scan now.
- `GET /v1/runs/{id}` - progress and per-source errors.

## Concurrency

- ATS tier: asyncio with `httpx`.
  Hundreds of boards are cheap because the work is waiting on the network.
  Concurrency is capped globally and per host.
- Board tier (later): JobSpy-derived adapters are synchronous.
  Run them in a thread pool, one slot per board, with their own delays.

## Storage

SQLite (WAL mode) through the standard library, behind a small `Store` class.
Tables: `boards` (the list, seeded from `boards.txt` on first run), `jobs`, `board_state` (last good read and last error per board) and `runs` (the last 50).
A job is keyed by its canonical apply URL, ported from `String.canonical`, and stores the posting as JSON plus first seen, last seen and removed-at.
A scan is applied in one transaction, so a crash leaves the database as it was.
A job missing from a successful read of its board is marked removed, not deleted, and is revived if it returns, keeping its original first-seen time.
A board that failed, or was not part of the scan, never removes anything.
Postings keep the first `seen` and the first known `opened` date, and take everything else from the latest feed.
The schema version is in `PRAGMA user_version`, and a database from a newer version is refused, not overwritten.

## Where today's Swift code goes

| Swift piece | Destination |
| --- | --- |
| `Scanner.fetch` and feed parsing | Service source adapters |
| `String.canonical` | Service normalizer |
| `Scanner.verify` | Service (liveness check at fetch time) |
| `Scanner.postingDate` | Service normalizer |
| `Scanner.originalBoards` | Seed data for the service source list |
| `Rules.*` | Service eligibility module, ported to Python. The Swift copy is deleted after parity. |
| `Job.same()`, `Library.merge()` | Stay in the app |
| Application data on `Job` (stage, path, applied, and so on) | Stays in the app |
| Logos (`Logos.swift`) | Stays in the app |

## Reliability

Every request goes through one place, `fetch.py`.

- A request that times out, cannot connect, or gets 429 or a 5xx is tried again, up to 3 times, waiting a random time that grows (or the host's `Retry-After`, up to 30 seconds).
  A 404 or other answer is final.
- Requests to one host are spaced out, and a host that throttles us is slowed down.
- A host that fails several requests in a row gets no retries until it answers again, so a dead host cannot stall a scan.

The adapters tell "could not check" apart from "closed".
A posting that cannot be confirmed is not stored as gone: the board is marked incomplete, and the store removes nothing for an incomplete board.
This matters because removal means "the board was read and the posting was not on it", and a failed check says nothing about that.

A board that keeps failing is skipped for a while (15 minutes, doubling, up to 6 hours) and tried again afterwards.
The breaker lives in the database next to the board's health, so it survives restarts.
The app needs no change for any of this: it already treats a board as read only when `lastOk` is newer than the run, and an incomplete or skipped board does not advance `lastOk`.

### Sleep, wake and no network

A Mac that sleeps in the middle of a scan must not turn that into an error.
- Before each run the service looks up a board host's name, which costs no traffic.
  If that fails there is no network, so the run does nothing: no board is marked failed, the breaker is not touched, and the scheduler tries again in a minute.
  Before this, a scan started right after a wake counted every board as failed.
- `GET /v1/status` says what is running, how far it is, whether the last try was offline, and when the last good scan and the last Simplify read were.
- The app never waits long on a scan.
  It starts one with `POST /v1/runs` and watches the board count move, and it gives up waiting only when the count stands still for 120 seconds on a clock that stops while the Mac sleeps.
  A scan it stopped watching carries on in the service, and the app takes the result on its next look.
- Once a minute, and after a wake once the network is back, the app asks for the status and takes any run it has not seen.
  The service keeps its own 15 minute schedule, so the app only asks for a scan when you press Refresh or the list has gone stale.
- Trouble is a short note on the openings line, never a popup.

## The Simplify list and the one week rule

A second source sits next to the company boards: the public SimplifyJobs `listings.json`, read by `scraper/simplify.py` as the built-in source `simplify:summer2027`.
It is one file of about 14 MB with the posted date and locations of every listing.
It is read every 4 hours (`SCRAPER_SIMPLIFY_INTERVAL`, 0 turns it off) and the file's ETag is sent, so an unchanged file costs one small request.
GitHub can throttle a list that is read too often, which is why this is slower than the 15 minute board scans.

What is kept:
- Active listings in the categories Software, AI/ML/Data and Quant. Hardware and Product are left out because the rules already exclude those roles.
- US locations only, and only the US ones are shown. The list's short forms ("LA", "Remote", a bare state name) are understood.
- Bachelor's or Associate's level, or no degree named.
- A term in the rolling year ahead (`scraper/terms.py`).
  `Season` and `Term` are fixed choices, not free text.
  A term counts if it starts after today and within 365 days.
  In December that is Winter, Spring, Summer and Fall of the next year.
  In April it is Summer and Fall of this year and Winter and Spring of the next.
  A listing naming several terms is kept if any is in the window, and its session is the earliest one.
- The list has no pay, so the "paid" rule cannot apply to it. Pay stays empty.

Only the last week is kept, for every source.
A posting counts from its posted date, or from the day it was first seen when it has none.
The store never takes in an older posting, and one that grows older than 7 days is removed and stays removed.
The app deletes any opening older than a week that was never applied to, once a day, and never touches anything with a status, a path or an application date.
Removed postings are forgotten by the service after 14 days.

## Scaling path

Scale means more sources, more concurrency and more reliability, in this order.

1. One process, one event loop, global and per-host caps.
   Enough for hundreds of boards.
2. A worker pool inside the same machine if a single loop saturates, for example for HTML parsing.
3. If hosting is ever chosen: the same code in a container, Postgres instead of SQLite, a queue between the scheduler and workers.
   The adapter and schema contracts do not change, which is why they are fixed first.

## Non-goals for now

- Accounts, multi-user data, cloud hosting.
- Scraping consumer job boards.
- Keeping a second copy of the eligibility rules in the app.
