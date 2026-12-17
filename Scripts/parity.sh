#!/bin/bash
# Scans the default boards with the Swift scanner and the Python service back to back, then diffs
# them. Needs the network. Output goes to the directory given as the first argument.
# Usage: Scripts/parity.sh <out dir>
set -euo pipefail
cd "$(dirname "$0")/.."
root="$PWD"
mkdir -p "${1:?usage: parity.sh <out dir>}" .build/checks
out="$(cd "$1" && pwd)"
boards="$root/services/scraper/src/scraper/boards.txt"

swiftc -module-cache-path .build/checks/modules \
    Sources/Internly/{Models,Scanner,Import,Logos,Flow,FlowLayout}.swift \
    Scripts/ParityDump.swift -o .build/checks/ParityDump

# Run both at about the same time so the feeds have little chance to change in between.
.build/checks/ParityDump "$boards" "$out/swift.json" &
swift_pid=$!
python="$root/services/scraper/.venv/bin/python"
"$python" -m scraper.parity "$boards" "$out/python.json"
wait "$swift_pid"

"$python" -m scraper.parity_diff "$out/swift.json" "$out/python.json"
