# Internly

Internly is a native macOS app for finding paid internships and tracking applications in one place.
It keeps your application history on your Mac and ships with its own scraper service for finding openings.

![Internly Discover design concept showing sample openings and a job detail pane](design/Discover.png)

The design previews use sample data.
See the [overview](design/Overview.png) and [application board](design/Applications.png) concepts.

## What it does

Discover lists US internships and co-ops from the public Simplify internship list and from a short list of 40 employer boards (Greenhouse, Lever and Ashby) that have produced openings, for every term that has not started yet, off-season ones included.
You apply in your browser, then choose Mark applied or let a matched confirmation email move the application for you.
For Greenhouse, Lever and Ashby postings, Auto fill fills the form in Chrome from your profile and waits for you to press Submit.
Each opening also gets an estimated resume score.
Applications keeps each application's own path through stages, so one can skip the OA and another can have three interview rounds, and Analytics shows how they all flowed.

Scraping, scoring and auto fill are three Python services inside the app bundle, so no Python install is needed.
The app starts it on a random local port, talks to it with a per-launch token, and stops it when the app quits.
If the service cannot start, the app falls back to its older built-in scanner and says why on the openings line.

Only the last 7 days of postings are kept.
Openings you never acted on are deleted once a day after that, and anything with a status or an application date is never touched.
Company logos are found for every company that has none, whenever you add or import applications.
See [usage](docs/usage.md) for the eligibility rules, the import format, logos, and privacy.

## Tech stack

- Swift 6.2 and SwiftUI, macOS 15 or later, no third-party Swift packages
- Python 3.13 with FastAPI, uvicorn, httpx2 and pydantic, from a hash-locked `requirements.lock`
- SQLite in WAL mode for the service's store
- python-build-standalone 3.13, bundled and signed inside `Internly.app`
- Playwright driving your installed Google Chrome, and pypdf for reading resumes
- pytest, ruff and mypy in strict mode for the service, and standalone Swift check programs for the app

## Architecture

```mermaid
flowchart LR
    App["Internly app (Store, ServiceProcess)"] -->|"spawn, token on stdin"| Serve["serve.py"]
    Serve --> API["app.py, FastAPI on 127.0.0.1"]
    App -->|"POST /v1/runs, GET /v1/jobs"| API
    API --> Sched["scheduler.py"]
    Sched -->|"every hour"| Runner["runner.py, ats.py"]
    Sched -->|"every 4 h"| Simplify["simplify.py"]
    Runner -->|"board feeds"| ATS["Greenhouse, Lever, Ashby"]
    Simplify -->|"listings.json, ETag"| GH["raw.githubusercontent.com"]
    Runner -->|"apply postings"| Store["store.py, SQLite"]
    Simplify -->|"apply postings"| Store
    API -->|"read postings"| Store
    App -->|"resume and description"| ATS2["ats service"]
    App -->|"profile, resume, job"| Apply["apply service"]
    Apply -->|"Playwright"| Chrome["visible Chrome"]
    App -->|"company names, domains"| Logos["Logos.swift, Clearbit and Google"]
```

On launch `ServiceProcess` starts `python -m scraper.serve`, writes a random token to its standard input, and reads back the port.
Closing that pipe is how the service learns the app is gone, so a force quit leaves nothing behind.
The scheduler reads each source and hands the postings to `store.py`, which records when each was first seen and drops what is too old or no longer listed.
The app then asks for a run, fetches `/v1/jobs`, and merges the postings into `state.json`.

## What building this taught me

I switched the store to WAL mode before checking its schema version, so opening a database from a newer version rewrote its header before the code refused it.
A subprocess test that compared the file's bytes before and after caught it.
The version check now runs first.

A board that failed halfway looked the same as a board that was empty, so postings vanished after a one-off network error.
I made the posting check return live, closed or unknown, and a board with unchecked postings now removes nothing and counts as incomplete.
A live comparison showed the built-in scanner had dropped two real postings this way.

My first plan for deleting week-old openings was an app-side cleanup, but the feeds keep listing old postings, so the next scan would have added them back.
The week rule moved into the store's upsert: an old posting is never stored, and one that ages out is removed and stays removed.
The app applies the same gate when it merges postings.

## Documentation

- [docs/usage.md](docs/usage.md): eligibility rules, the Simplify list, import format, logos, privacy.
- [docs/autofill.md](docs/autofill.md): the profile, resume scores and auto fill.
- [docs/scraper-service/architecture.md](docs/scraper-service/architecture.md): the service design, job schema, and reliability rules.
- [docs/scraper-service/packaging.md](docs/scraper-service/packaging.md): how Python is bundled, signed, started and stopped.
- [docs/scraper-service/roadmap.md](docs/scraper-service/roadmap.md): the phases, what is done, and what comes next.
- [docs/scraper-service/language-decision.md](docs/scraper-service/language-decision.md) and [open-questions.md](docs/scraper-service/open-questions.md): why Python, and what is undecided.
- [docs/scraper-service/parity-report.md](docs/scraper-service/parity-report.md): how closely the service matched the Swift scanner.
- [services/scraper](services/scraper/README.md): running and testing the service on its own.

## License

PolyForm Noncommercial 1.0.0. See [LICENSE](LICENSE).
You can read, run, change and share it for noncommercial use, but not sell it or use it commercially.
Anyone who shares a copy has to keep the license and the Required Notice line with the author's name.
This is source-available, not open source in the OSI sense, and it does not cover the Internly name.

## Quick start

Use macOS 15 or later with Swift 6.2 and Apple's command line developer tools.
The first build downloads the pinned Python once and caches it in `build/cache`.

```bash
./build.sh
open build/Internly.app
```

The app is signed ad hoc for local use and has not been notarized.
`INTERNLY_SKIP_SERVICE=1 ./build.sh` skips the service for a quick Swift-only build, and `INTERNLY_BUILD_DIR` builds somewhere other than `build/`.

```bash
./Scripts/test.sh
./Scripts/pytest.sh
./Scripts/app-e2e.sh
```

The last command builds into a scratch folder and runs the real app on scratch data, so it never touches your own Internly.
