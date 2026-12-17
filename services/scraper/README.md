# Internly scraper service

Scrapes job postings and serves them to the Internly app.
Design and plan are in [docs/scraper-service](../../docs/scraper-service/architecture.md).

Status: Phase 1.
The API and the `Job` contract exist, and no sources are wired in yet, so `/v1/jobs` returns an empty list.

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
```

## Check

```bash
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/mypy
.venv/bin/pytest
```

## The contract

`contract/jobs.sample.json` is a sample response.
Both sides test against it.
The Python tests check the models emit it, and `Tests/InternlyTests/ServiceContract.swift` decodes it into the app's real `Job`.

`contract/jobs.schema.json` is generated from the models.
After changing `src/scraper/models.py`, regenerate it with `.venv/bin/python -m scraper.schema`.
