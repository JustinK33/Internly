#!/bin/bash
# Starts the real scraper service on a scratch port and database, runs the app's service client
# against it, and compares the result with the built-in scanner. Needs the network.
# Usage: Scripts/service-e2e.sh <scratch dir>
set -euo pipefail
cd "$(dirname "$0")/.."
root="$PWD"
mkdir -p "${1:?usage: service-e2e.sh <scratch dir>}" .build/checks
scratch="$(cd "$1" && pwd)"
rm -f "$scratch"/e2e.db*
port=8767

swiftc -module-cache-path .build/checks/modules \
    Sources/Internly/{Models,Scanner,Import,Logos,Flow,FlowLayout,Posting,Service}.swift \
    Scripts/ServiceE2E.swift -o .build/checks/ServiceE2E

SCRAPER_DB="$scratch/e2e.db" SCRAPER_INTERVAL=0 \
    services/scraper/.venv/bin/uvicorn scraper.app:create_app --factory \
    --host 127.0.0.1 --port "$port" > "$scratch/e2e-service.log" 2>&1 &
service=$!
trap 'kill "$service" 2>/dev/null || true' EXIT

for _ in $(seq 1 50); do
    curl -fs "http://127.0.0.1:$port/v1/health" > /dev/null && break
    sleep 0.2
done

.build/checks/ServiceE2E "http://127.0.0.1:$port" services/scraper/src/scraper/boards.txt
