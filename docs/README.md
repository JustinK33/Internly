# Internly docs

This directory holds usage notes, design notes and plans for Internly.
For build instructions, see the [root README](../README.md).
For how the app behaves day to day, see [usage](usage.md).

## Scraper service

Scraping moved out of the Swift app into a Python service that ships inside the app.
The notes below are the design and the record of how it got there.
Read these in order.

1. [JobSpy analysis](jobspy-analysis.md) - how the reference project is built, and what to reuse.
2. [Architecture](scraper-service/architecture.md) - the target design.
3. [Language decision](scraper-service/language-decision.md) - why Python, and what it costs.
4. [Roadmap](scraper-service/roadmap.md) - phased steps with exit checks.
5. [Open questions](scraper-service/open-questions.md) - what is still undecided.
6. [Phase 2 parity report](scraper-service/parity-report.md) - how closely the Python service matches the Swift scanner.
7. [Packaging](scraper-service/packaging.md) - how the service is bundled, signed, started and stopped.

## Decisions so far

These were agreed on 2026-12-16.

- Sources: public ATS feeds first (Greenhouse, Lever, Ashby). Consumer job boards later, as an isolated tier.
- Hosting: a local sidecar process for the Mac app only. No cloud for now.
- Language: Python.
- Layout: monorepo. Service code goes in `services/scraper/`, docs in `docs/`.
- Schema: keep the app's existing `Job` shape. The service emits the posting fields of `Job` with the same names. Application data (stage, path, applied) stays in the app.
- Eligibility rules (`Rules` in `Scanner.swift`): they move into the service (decided 2026-12-16, option A). `session`, `pay` and `mode` on `Job` are rule outputs, so the service emits finished `Job` posting fields. The Swift copy is deleted once the Python port matches it, so there is one source of truth.
- Scalability: the service should be built to scale, so it is designed as an independent backend (stateless adapters, explicit limits, storage behind an interface), not a helper bolted onto the app.
