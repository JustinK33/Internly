# Internly scraper service

Scrapes job postings from employer boards and serves them to the Internly app.
Design and plan are in [docs/scraper-service](../../docs/scraper-service/architecture.md).

Status: Phase 2.
The service reads Greenhouse, Lever and Ashby boards, applies the eligibility rules, and serves the result.
Results are kept in memory, and the app does not use the service yet.

## Setup

Use Python 3.13.

```bash
cd services/scraper
python3.13 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Run

```bash
.venv/bin/uvicorn scraper.app:app --host 127.0.0.1 --port 8765
curl -X POST http://127.0.0.1:8765/v1/runs
curl http://127.0.0.1:8765/v1/runs/<id>
curl http://127.0.0.1:8765/v1/jobs
```

A scan of the 174 default boards takes about 30 seconds.
`POST /v1/runs` accepts an optional body, `{"boards": ["greenhouse:figma:Figma"]}`, to scan other boards.
Only one scan runs at a time, and starting another returns the running one.

## Check

```bash
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/mypy
.venv/bin/pytest
```

The tests do not use the network.
They run the adapters against an in-memory fake of the three sites (`tests/fakeweb.py`).

## Where things are

| File | What it does |
| --- | --- |
| `src/scraper/rules.py` | Eligibility rules and HTML to text. Ported from `Rules` in `Scanner.swift`. |
| `src/scraper/text.py`, `dates.py` | `key`, `web`, `canonical` and the posting date from a page. |
| `src/scraper/ats.py` | Greenhouse, Lever and Ashby: feed URLs, row to posting, live check. |
| `src/scraper/runner.py` | Scans many boards, a few at a time. A failed board never stops the others. |
| `src/scraper/fetch.py` | HTTP with timeouts and a per-host request cap. |
| `src/scraper/boards.txt` | The default board list, copied from `Scanner.defaults`. |
| `src/scraper/app.py` | The HTTP API. |
| `src/scraper/models.py` | The wire contract. It mirrors the posting fields of the app's `Job`. |

## The contract

`contract/jobs.sample.json` is a sample response.
Both sides test against it.
The Python tests check the models emit it, and `Tests/InternlyTests/ServiceContract.swift` decodes it into the app's real `Job`.

`contract/jobs.schema.json` is generated from the models.
After changing `src/scraper/models.py`, regenerate it with `.venv/bin/python -m scraper.schema`.

## Keeping the port honest

The rules were ported from Swift, and the Swift code is still the reference until Phase 4.
Two scripts compare them.

- `Scripts/rules-golden.sh` records what the Swift code returns for `tests/fixtures/rules_inputs.json` into `rules_golden.json`.
  The Python tests assert the same outputs. Rerun it only if you add inputs.
- `Scripts/parity.sh <out dir>` scans the default boards with both scanners and diffs the results.
  It needs the network. See [the parity report](../../docs/scraper-service/parity-report.md).
