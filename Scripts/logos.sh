#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .build/checks
swiftc -module-cache-path .build/checks/modules \
    Sources/Internly/{Models,Scanner,Logos}.swift Scripts/Backfill.swift -o .build/checks/backfill
.build/checks/backfill
