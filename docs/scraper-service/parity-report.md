# Phase 2 parity report

This report records how closely the Python service matches the Swift scanner.
The Swift scanner is the reference until the app switches over in Phase 4.

## Result

On the 174 default boards, the two scanners returned the same postings with identical fields.

| | Swift | Python |
| --- | --- | --- |
| Eligible postings | 74 | 74 |
| Postings in both | 74 | 74 |
| Postings with any differing field | 0 | 0 |
| Feed entries checked | 23,515 | 23,595 |
| Boards that failed | 1 (Hermeus) | 0 |

The fields compared are `company`, `title`, `link`, `posting`, `req`, `source`, `location`, `mode`, `session`, `pay`, `details`, `employerID` and `opened`.
`details` is the full description text, so a regex difference anywhere in `plain`, `term`, `salary` or `undergraduate` would have shown up.
Postings are matched by canonical apply URL.

## The one difference

Swift reported the Hermeus board as failed in the comparison run, and Python read it fine.
The checked-entry gap explains it exactly: Hermeus has 80 feed entries, and 23,595 minus 23,515 is 80.
Hermeus answered 200 on three direct requests right afterward, and Swift read it fine in an earlier run.
So this was a transient failure, most likely a timeout on the 1.2 MB response while both scanners ran at once.
I have not found the exact cause, so treat "transient" as the best explanation and not a proven one.

It is also the argument for Phase 5.
Neither scanner retries, and a single dropped connection loses a whole board for that run.

## Second comparison run (after Phase 3)

Repeated after the store and scheduler were added, because the runner changed.
The 74 postings and all their fields were identical again.
This time Python lost one board (Tinder) and Swift read everything.
The Tinder feed answered 200 on three direct requests afterwards, so it was transient too.
Across the two runs each scanner lost one board to a one-off failure, both times on a large Lever feed (over 1 MB) while the two scanners ran at once.
That is the evidence for retries in Phase 5.

## What the end-to-end runs showed about the built-in scanner

The Swift scanner has no retries, and when one request for a single posting fails it drops that posting while still counting the board as read.
In an end-to-end run after Phase 5, the built-in scanner lost two real postings this way (an Affirm internship and an Anduril co-op) on boards it reported as read.
The service found both, because it retries and does not treat a failed check as a closed posting.
The e2e script now fails if the built-in scanner finds a posting the service does not, and only notes the other direction.

## Other runs

- The service alone scanned the same boards in 27 seconds: 174 boards, 23,596 entries checked, 74 postings, 0 failures.
- A first Swift run showed 74 postings, 0 failures and 23,595 entries.
- The entry counts move by one or two between runs because employers add and remove postings.
  The eligible set was the same each time.

## How the port is pinned

Parity on live data only covers whatever happens to be posted today, so the port is also pinned offline.

- `Scripts/rules-golden.sh` runs the Swift `Rules`, `String.plain`, `key`, `web`, `canonical` and `Scanner.postingDate` over `services/scraper/tests/fixtures/rules_inputs.json` and records the outputs in `rules_golden.json`.
- The Python tests assert the same outputs.
  There are 404 cases, including the 17 from `Discovery.swift`.
- Writing the first version of `term` against this corpus found a real porting mistake (a `for ... where` filter that I read as a plain loop), which the 17 ported cases alone did not catch.

To repeat the live comparison, run `Scripts/parity.sh <out dir>`.
It needs the network and exits non-zero if anything differs.

## Where Python deliberately differs from Swift

Two Swift behaviors looked like bugs and were left out of the golden corpus instead of copied.

- An offset of `+24:00` in a timestamp is accepted by Swift and shifted by two hours.
- A fraction of more than about nine digits gives a timestamp one second early.

Neither appears in real feeds.
The Python code rejects an out-of-range offset and does not claim to match Swift on these.

`canonical` re-encodes query strings the way `URLComponents` does, which includes odd results such as `%2B` becoming `+`.
It is only the service's own dedupe key and is never sent to the app, so it matches Swift on real job URLs and the corpus, and no further effort went into exotic queries.

## Known gaps

- A date with no time, such as `2026-08-14`, becomes midnight in the machine's local time zone, as in Swift.
  On a server in another time zone the same date could land on a different day.
  This is fine for a local sidecar and must be revisited before any hosting.
- `seen` is the time of the scan, because nothing is stored yet.
  Phase 3 keeps the first-seen time.
- There are no retries or backoff yet.
  See Phase 5.
