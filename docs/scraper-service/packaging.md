# Packaging and lifecycle

How the Python services ship inside `Internly.app` and how the app runs them.
The `ats` and `apply` services use the same interpreter and launch rules as the scraper, through `services/common`, and start the first time they are needed.
Decided on 2026-12-17: bundled and on by default, this Mac only, alive only while Internly runs.

## What is in the app

`Contents/Resources/service/python` holds a relocatable CPython 3.13 from python-build-standalone, plus the locked packages and the `scraper` package.
The release, asset name and SHA-256 are pinned in `Scripts/service-runtime.env`.
`services/scraper/requirements.lock` pins every package with hashes, and `Scripts/lock-service.sh` regenerates it.
The bundle adds about 240 MB, most of it Playwright's browser driver. It was about 74 MB with the scraper alone.
It starts healthy in about 0.25 seconds and idles at about 64 MB.

## Building

`./build.sh` calls `Scripts/bundle-service.sh`, which downloads and verifies the interpreter (cached in `build/cache`), installs the locked packages with `--require-hashes`, removes what is not needed, precompiles everything and signs every Mach-O file before the app itself is signed.
It also checks that nothing links outside the app.

- `INTERNLY_BUILD_DIR` builds somewhere other than `build/`.
  `build.sh` refuses to build into a folder whose Internly is running.
- `INTERNLY_SKIP_SERVICE=1` leaves the service out. The app then uses its built-in scanner.
- `SIGN_IDENTITY` is the signing identity, `-` (ad hoc) by default.
  Notarization is not set up because the app is for this Mac only.

## Running

The app starts `python -B -I -X utf8 -m scraper.serve` with a minimal environment.
`-B` and the precompiled files mean nothing is ever written into the signed bundle.

1. The app writes a random 32 byte token to the service's standard input and keeps that pipe open.
2. The service takes a lock on its database, binds a random port on `127.0.0.1` and prints one ready line with the port.
3. Every request carries `Authorization: Bearer <token>`.
   Anything else gets 401, including the health check.
4. When the pipe closes the service exits.
   That covers a normal quit, a crash and `kill -9` of the app, so no service is left behind.

Exit codes: 2 another service holds the data, 3 the database is unusable or from a newer version, 4 no token.
These are shown in plain words in Settings and are not retried.
A service that dies while running is restarted after 1, 2 and 4 seconds, then given up on for ten minutes.
While there is no service, scans use the built-in scanner and the report line says why.

## Data and logs

`INTERNLY_DATA` replaces the data folder (`~/Library/Application Support/Internly`), which is how tests run the real app on scratch data.
The database is `scraper.db` and the log is `logs/scraper.log`, rotated at 1 MB.
The token is made at launch and is never written to disk, a log or a command line.

## Board list

A fresh service database holds the default boards.
Once per run the app asks `GET /v1/sources` and compares.
If the service still has the default list and the app's list differs, the app sends its own.
If the service list was changed, the app shows that one.

## Checks

`Scripts/app-e2e.sh` builds into a scratch folder and runs the real app on scratch data.
It checks that the service appears, a scan reports the default boards, a killed service is restarted, a second copy gets no service, a force quit leaves no service, the signature stays valid and real data is untouched.
