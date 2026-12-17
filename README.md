# Internly

Internly is a native macOS app for finding paid internships and tracking applications in one place.
It reads public employer boards, keeps a local application history, and can use Apple Mail to identify recruiting updates.

![Internly Discover design concept showing sample openings and a job detail pane](design/Discover.png)

The design previews use sample data.
See the [overview](design/Overview.png) and [application board](design/Applications.png) concepts.

## Build and run

Use macOS 15 or later with Swift 6.2 and Apple's command line developer tools.
From the repository root, run the following commands.

```bash
./build.sh
open build/Internly.app
```

The build script compiles the release executable, generates the icon, and signs the app locally.
The bundle is intended for local use and has not been notarized for distribution.
No API key or hosted backend is required.

## Find openings

Open Discover to filter by role, location, work arrangement, pay, session, and freshness.
Apply opens the employer's application in your browser.
After you submit, choose Mark applied or wait for a matched confirmation email.
Matched applications disappear from Discover and remain in Applications.

The current eligibility rules target US undergraduate internships and co-ops for a May 2028 graduate, starting with 2027 sessions.
A published pay range qualifies if its upper end reaches $17 per hour.
Explicitly paid roles with undisclosed amounts can also appear.
The scanner uses text matching, so check the employer's posting for eligibility, compensation, and deadlines.

Settings accepts one employer board per line in the following format.

```text
greenhouse:figma:Figma
ashby:notion:Notion
lever:zoox:Zoox
```

Checks run about every 15 minutes while the app is running and your Mac is awake.
Availability depends on each employer's public feed.
When the opening date is unknown, the app labels the first discovery date separately.

## Scraper service

Internly ships with a scraper service inside the app and uses it by default.
Settings has a "Scraper service" switch to turn it off.
The service remembers when each opening first appeared.
It lives only while Internly runs.
If it cannot start, the app falls back to its own scanner and says why on the openings line.
Openings also come from the public Simplify internship list, read every 4 hours, for the coming year of terms including off-season ones.
Only the last week of postings is kept, and openings you never applied to are deleted after a week.
See [packaging](docs/scraper-service/packaging.md) for how it is built and started, and [services/scraper](services/scraper/README.md) for the service itself.

## Track applications

Import a CSV or the first worksheet of an XLSX file from Applications.
Use Company and Role/Team as headers, with optional Application Link, Date Opened, Date Applied, Status, First response, Session, Location, and Pay columns.
Use full dates such as `2026-10-06` to avoid guessing the year.

Move cards between stages or edit a row in Table view.
Each application keeps its path, such as Applied, OA, Interview, Interview 2, Final round, Offer.
Paths differ per application, so one can skip the OA and another can have three interview rounds.
Use Edit path in a card or status menu to add, reorder, date or remove steps, or Add interview round for the next round.
A status written as `Applied → OA → Interview → Rejected` in an imported sheet becomes a path.
Analytics shows how all your applications flowed through their paths.
The rejected list keeps the stage reached before rejection, so an interview still counts even if the application ends in rejection.
The activity heatmap uses submission dates.
Click a green square to see that day's applications.
Average response time uses calendar days between submission and the first known substantive reply.

## Privacy and optional mail sync

The app stores application records in `~/Library/Application Support/Internly/state.json`.
All copies of Internly running under the same macOS account share that file.
Keep it, any backups, and your spreadsheet exports private.

To enable mail updates, configure Gmail in Apple Mail and enter its Mail account name in Settings.
Grant macOS Automation permission when prompted.
The app reads subjects, message IDs, and received dates through Apple Mail and processes them locally.
Review uncertain matches using the bell icon.
Employer feeds, posting checks, and company logo downloads require network access.

## Company logos

Whenever you add, import or mark an application applied, and after a scan, Internly looks for the logo of every company that has none.
Company names go to Clearbit, and their domains go to Google and to the company's own website, which is read once for its icon.
Each company is tried once and remembered in `state.json`. Settings has "Retry not found" for the ones that failed.
Icons are cached in the `logos` folder next to `state.json`.
To fix a wrong or missing one, add `{"Company name": "domain.com"}` to `domains.json` beside that folder and delete the cached PNG.
To fetch logos from the command line, run the following command.

```bash
./Scripts/logos.sh
```

## Test

Run the offline checks from the repository root.

```bash
./Scripts/test.sh
```

The checks cover eligibility, duplicate listings, application visibility, activity dates, rejection history, and first-response timing.
They use synthetic records and do not require a mailbox or a live tracker.
