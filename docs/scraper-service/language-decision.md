# Decision: language for the scraper service

Status: accepted on 2026-12-16 (Python), revisit if packaging proves painful.

## Context

The service fetches job feeds, normalizes them and stores them.
It runs as a local sidecar inside the Mac app, so it ships as part of `Internly.app`.
The first tier reads public JSON feeds.
A later optional tier scrapes consumer job boards, where sites actively block bots.

## What actually limits speed

Scraping is network-bound.
A fetch spends almost all its time waiting for the remote server.
On top of that, polite scrapers add deliberate delays (JobSpy sleeps 3 to 7 seconds between pages).
CPU work is small: parse JSON or HTML, run a few regexes.

So a faster language does not make the service faster.
Concurrency model and politeness limits decide throughput, and every candidate language handles that well enough.
The useful questions are about ecosystem, anti-bot capability, deployment and maintenance.

## Options

| | Python | Go | Swift | Hybrid (Go core, Python workers) |
| --- | --- | --- | --- | --- |
| Reuse JobSpy code | Almost as-is | Rewrite | Rewrite | Boards only |
| Chrome TLS impersonation | `curl_cffi` | Partial (`utls`) | None | In Python workers |
| HTML parsing and markdown | Mature | Good | Weak | Mixed |
| Async fetching | `asyncio` and `httpx` | Goroutines, excellent | Structured concurrency, good | Both |
| Memory per idle process | Higher | Low | Low | Higher |
| Packaging inside a Mac app | Hard part: bundle an interpreter | Single static binary | Native | Two runtimes |
| Shares code with the app | No | No | Models only, since `Rules` now live in the service | No |
| Moving parts | Fewest | Few | Few | Most |

## Decision

Use Python.

- The board tier depends on `curl_cffi`, and JobSpy's scrapers are already written for it.
- The ATS tier is trivial in any language, so it should not drive the choice.
- Adapters can start small and gain the board tier later without a rewrite.

## Costs we accept

- Packaging. A sidecar needs a bundled interpreter or a frozen binary (uv-managed runtime, PyInstaller or Nuitka), and it must be code signed. This is the biggest risk and is tracked in [open questions](open-questions.md).
- Startup time and memory are worse than a native binary.
- Type safety is weaker. We mitigate with pydantic models at the boundaries and `mypy --strict`, as JobSpy does.

## Escape hatch

The service boundary is an HTTP API with a versioned JSON schema.
If packaging is too costly, the ATS tier can be rewritten in Go or Swift behind the same API, and only the board tier would stay in Python.
Nothing in the app depends on the service's language.

## What would make us revisit

- The bundled sidecar is too large or too slow to start for a menu-bar style app.
- Notarization of the bundled runtime keeps failing.
- We drop the board tier for good, which removes the main reason for Python.
