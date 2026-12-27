# Using Internly

The details behind the root README: how openings are chosen, what the import accepts, and where your data lives.

## Find openings

Open Discover to filter by role, location, work type, pay, session, and freshness.
Apply opens the employer's application in your browser.
For filling it in for you, and for resume scores, see [auto fill](autofill.md).
After you submit, choose Mark applied or wait for a matched confirmation email.
Matched applications disappear from Discover and remain in Applications.
A posting that does not say how the work is done shows "Onsite, Hybrid, Remote" and matches every work type filter.

The eligibility rules target US undergraduate internships and co-ops for a May 2028 graduate.
A published pay range qualifies if its upper end reaches $17 per hour.
Explicitly paid roles with undisclosed amounts can also appear.
The scanner uses text matching, so check the employer's posting for eligibility, compensation, and deadlines.

Settings accepts one employer board per line in the following format.

```text
greenhouse:figma:Figma
ashby:notion:Notion
lever:zoox:Zoox
```

The default list is the 40 boards that have ever produced an opening, because the other 134 never did and mostly repeated what the Simplify list already has.
The pruned ones are in [boards-pruned.txt](scraper-service/boards-pruned.txt), and you can paste any back into Settings.
Company boards are checked about every hour while the app is running and your Mac is awake.
Boards are the only source of pay ranges, because the Simplify list has none.
When the opening date is unknown, the app labels the first discovery date separately.

## The Simplify list and the one week rule

The service also reads the public Simplify internship list every 4 hours.
It keeps active software, data, AI and quant internships in the US that are open to Bachelor's students.
Terms are a fixed set of choices, and every term that has not started yet counts, however far ahead.
Once a term begins it drops out.
The list has no pay, so these postings carry none.

Every source follows one rule: only the last 7 days of postings are kept.
A posting counts from its posted date, or from the day it was first seen when it has none.
Once a day the app deletes openings older than a week that you never acted on.
Anything with a status, a path, or an application date is never deleted.
Right click an application and choose Delete to remove an entry by hand, after a confirmation.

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

## Company logos

Whenever you add, import or mark an application applied, and after a scan, Internly looks for the logo of every company that has none.
Company names go to Clearbit, and their domains go to Google and to the company's own website, which is read once for its icon.
Each company is tried once and remembered in `state.json`.
Settings has "Retry not found" for the ones that failed.
Icons are cached in the `logos` folder next to `state.json`.
To fix a wrong or missing one, add `{"Company name": "domain.com"}` to `domains.json` beside that folder and delete the cached PNG.
To fetch logos from the command line, run `./Scripts/logos.sh`.

## Privacy and optional mail sync

The app stores application records in `~/Library/Application Support/Internly/state.json`.
All copies of Internly running under the same macOS account share that file.
Set `INTERNLY_DATA` to use another folder, for example when testing.
Keep the file, any backups, and your spreadsheet exports private.

To enable mail updates, configure Gmail in Apple Mail and enter its Mail account name in Settings.
Grant macOS Automation permission when prompted.
The app reads subjects, message IDs, and received dates through Apple Mail and processes them locally.
Review uncertain matches using the bell icon.
Employer feeds, the Simplify list, posting checks, and logo downloads require network access.
