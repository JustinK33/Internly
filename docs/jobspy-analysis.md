# JobSpy analysis

This note records how [JobSpy](https://github.com/speedyapply/JobSpy) is built.
We read python-jobspy 1.5.0 (MIT license) to decide what to reuse for the Internly scraper service.
All paths below are relative to the `jobspy/` package in that project.

## Shape of the project

JobSpy is a library first.
A CLI (`cli.py`) and an MCP server (`mcp.py`) wrap the same function.
It has no server, no database and no scheduler.

| Piece | File | Role |
| --- | --- | --- |
| Entry point | `__init__.py` | `scrape_jobs()` validates input and fans out to boards |
| Registry | `__init__.py` | `SCRAPER_MAPPING` maps a `Site` enum to a scraper class |
| Contract | `model.py` | `Scraper` abstract base, `ScraperInput`, `JobPost` |
| HTTP helpers | `util.py` | Session classes, status check, description conversion |
| Boards | `linkedin/`, `indeed/`, `ziprecruiter/`, `glassdoor/`, `google/`, `seek/`, `naukri/`, `bayt/`, `bdjobs/`, `hellowork/` | One package per board |

## How a scrape runs

1. `scrape_jobs()` builds a `ScraperInput` (pydantic) from its arguments and turns validation errors into one `ValueError`.
2. It starts a `ThreadPoolExecutor` and runs one board scraper per thread.
3. Each scraper pages through its board sequentially, parses results into `JobPost` objects, and stops at `results_wanted`.
4. Results are merged into a pandas DataFrame, sorted by site and date.
5. Failures and warnings are attached to `DataFrame.attrs`, per site.

Parallelism is across boards only.
Pages within one board never overlap.

## Contract between boards and the core

Every board implements one method.

```python
class Scraper(ABC):
    def scrape(self, scraper_input: ScraperInput) -> list[JobPost]: ...
```

Scrapers do not raise.
They call `self.fail(msg)` or `self.warn(msg)` and return whatever they have.
This makes partial success normal, which suits scraping, where one board is often blocked while the others work.

## Normalized schema

`JobPost` in `model.py` is the common shape.
Key fields are `id`, `site`, `job_url`, `title`, `company`, `location`, `date_posted`, `job_type`, pay (`interval`, `min_amount`, `max_amount`, `currency`), `is_remote`, `description`, `emails`, and some company metadata.
`annualised()` converts hourly, weekly and monthly pay to yearly using fixed factors.
Pay may come from structured data or be guessed from description text (`salary_source` records which).

## HTTP and anti-block tactics

- `RequestsRotating` wraps `requests.Session` and `TLSRotating` wraps `curl_cffi` with `impersonate="chrome"`. Both round-robin through a proxy list and use a 15 second timeout.
- LinkedIn and ZipRecruiter sleep a random 3 to 7 seconds between pages. LinkedIn also clears cookies on every request.
- `check_status()` raises on any non-200 and hints "use a proxy" for 403 and 429.
- There is no retry, backoff, per-host rate limit or circuit breaker.

## Per-board parsing

- LinkedIn reads the public guest search endpoint and parses HTML cards with BeautifulSoup.
- Indeed calls an undocumented GraphQL endpoint at `apis.indeed.com`.
- Other boards use a mix of JSON endpoints and HTML.
- Descriptions are converted to markdown, plain text or HTML with `markdownify` and BeautifulSoup.

These endpoints are not public APIs.
They change without notice, so each scraper is a maintenance liability.

## What JobSpy does not have

These are gaps for any service we build.

- Persistence and cross-run deduplication.
- Scheduling.
- Detecting that a job was removed.
- Per-source rate limits, retries, circuit breakers.
- Metrics and structured logs.
- An HTTP API.

## Reuse, adapt or drop

| Item | Decision | Reason |
| --- | --- | --- |
| `Scraper` contract and the "never raise, collect errors" model | Adapt | Good fit. Return a result object instead of a list so errors travel with it. |
| `JobPost` schema | Drop as our schema | Our schema is the app's existing `Job`. A board adapter maps its fields into `Job`'s posting fields. `JobPost` is only a reference for what boards expose. |
| `curl_cffi` TLS impersonation | Reuse later | Only needed for the consumer board tier. |
| Proxy rotation session classes | Reuse later | Same. |
| LinkedIn and Indeed scrapers | Reuse later | Optional tier. See open questions on terms of service. |
| `ThreadPoolExecutor` fan-out | Drop for ATS tier | The ATS tier is async I/O. Keep threads only for sync board adapters. |
| pandas DataFrame output | Drop | A service returns JSON. pandas is a heavy dependency for no gain. |
| MCP server and CLI | Drop | Not needed. |

## License

JobSpy is MIT licensed.
If we copy code from it, keep its copyright notice and license text with that code.
