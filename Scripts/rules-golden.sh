#!/bin/bash
# Regenerates services/scraper/tests/fixtures/rules_golden.json from the Swift Rules.
# Only needed while the Swift Rules exist. They are deleted once the app uses the service.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .build/checks
swiftc -module-cache-path .build/checks/modules \
    Sources/Internly/{Models,Scanner,Import,Logos,Flow,FlowLayout}.swift \
    Scripts/RulesGolden.swift -o .build/checks/RulesGolden
fixtures=services/scraper/tests/fixtures
.build/checks/RulesGolden "$fixtures/rules_inputs.json" "$fixtures/rules_golden.json"
