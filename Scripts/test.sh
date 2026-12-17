#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .build/checks
for suite in Discovery Outcomes LogoLookup Paths FlowLayoutChecks ServiceContract; do
    swiftc -module-cache-path .build/checks/modules \
        Sources/Internly/{Models,Scanner,Import,Logos,Flow,FlowLayout,Posting}.swift \
        "Tests/InternlyTests/$suite.swift" -o ".build/checks/$suite"
    ".build/checks/$suite"
done
