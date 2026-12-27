# Internly scraper service

Scrapes job postings from employer boards and serves them to the Internly app.
Design and plan are in [docs/scraper-service](../../docs/scraper-service/architecture.md).

The service reads Greenhouse, Lever and Ashby boards and the public Simplify list, applies the eligibility rules, and serves the result.
Results are stored in SQLite, so the service remembers when it first saw each posting and notices when one disappears.
Only the last 7 days of postings are kept.
The app bundles this service and runs it by default.

## Setup

Use Python 3.13.

```bash
cd services/scraper
python3.13 -m venv .venv
.venv/bin/pip install -e ../common -e ".[dev]"
```

## Inside the app

`./build.sh` bundles this service into `Internly.app`, and the app starts it with `python -m scraper.serve`.
See [packaging](../../docs/scraper-service/packaging.md).
The app talks to it with a bearer token, so every route answers 401 without one.
`GET /v1/sources` also returns `isDefault`, true while the list is still the one in `boards.txt`.
`INTERNLY_DATA`, `INTERNLY_BUILD_DIR`, `INTERNLY_SKIP_SERVICE` and `SIGN_IDENTITY` are described there.

## Run by hand

```bash
.venv/bin/uvicorn scraper.app:create_app --factory --host 127.0.0.1 --port 8765
curl -X POST http://127.0.0.1:8765/v1/runs
curl http://127.0.0.1:8765/v1/runs/<id>
curl http://127.0.0.1:8765/v1/jobs
curl http://127.0.0.1:8765/v1/sources
```

The service scans the boards by itself every hour, and once at startup if the last good scan is older than that.
`POST /v1/runs` starts a scan now.
`PUT /v1/sources` with `{"boards": [...]}` replaces the board list.
`GET /v1/jobs?since=<time>&includeRemoved=true` returns what changed, including postings that were removed.
The Simplify list is read every 4 hours, and `SCRAPER_SIMPLIFY_INTERVAL` (seconds, 0 for off) changes that.
It shows up in `GET /v1/sources` as a built-in source (`builtIn: true`) that cannot be put on the board list.
`GET /v1/stats` shows requests, retries, throttles and timeouts per host since the service started, and the last run.
`GET /v1/sources` shows each board's failures, whether it is cooling down, and how many postings could not be checked.
`POST /v1/runs` takes `{"force": true}` to also scan boards that are cooling down.
Each run writes one summary line to the log, such as `run=... boards=174 read=174 failed=0 incomplete=0 skipped=0 jobs=74 retries=0 duration=47.5s`.

Settings are environment variables.

| Variable | Default | Meaning |
| --- | --- | --- |
| `SCRAPER_DB` | `~/Library/Application Support/Internly/scraper.db` | Database file. |
| `SCRAPER_INTERVAL` | `900` | Seconds between scans. `0` turns the scheduler off. |
| `SCRAPER_CONCURRENCY` | `6` | Boards read at once. |
| `SCRAPER_RETRIES` | `3` | Tries per request, the first included. |
| `SCRAPER_HOST_RPS` | `10` | Requests per second to one host. `0` for no limit. |

A scan of the default boards takes well under a minute.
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
| `src/scraper/store.py` | SQLite: boards, jobs with first seen and removed, runs. A scan is applied in one transaction. |
| `src/scraper/scheduler.py` | Repeats a scan on an interval. A crashing scan is retried after the interval, not at once. |
| `src/scraper/config.py` | Settings from the environment. |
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
  The Python tests assert the same outputs.
  Rerun it only if you add inputs.
- `Scripts/parity.sh <out dir>` scans the default boards with both scanners and diffs the results.
  It needs the network.
  See [the parity report](../../docs/scraper-service/parity-report.md).
