#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .build/checks
for suite in Discovery Outcomes LogoLookup LogoSweepChecks FreshnessChecks FreshnessLevelChecks ScanWatcherChecks Paths FlowLayoutChecks ServiceContract ServiceClientChecks ServiceProcessChecks ProfileChecks ATSChecks ApplyChecks; do
    swiftc -module-cache-path .build/checks/modules \
        Sources/Internly/{Models,Scanner,Import,Logos,Flow,FlowLayout,Posting,Service,ServiceProcess,LogoSweep,Profile,AutofillSettings,ATS,DescriptionText,Apply}.swift \
        "Tests/InternlyTests/$suite.swift" -o ".build/checks/$suite"
    ".build/checks/$suite"
done
