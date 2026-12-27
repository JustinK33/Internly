#!/bin/bash
set -eu
cd "$(dirname "$0")"
# INTERNLY_BUILD_DIR builds somewhere else, so a test build never touches the app you use.
# INTERNLY_SKIP_SERVICE=1 leaves out the scraper service, for quick builds. SIGN_IDENTITY is the
# code signing identity, "-" (ad hoc, this Mac only) by default.
out="${INTERNLY_BUILD_DIR:-build}"
mkdir -p "$out"
out="$(cd "$out" && pwd)"
app="$out/Internly.app"
identity="${SIGN_IDENTITY:--}"
# INTERNLY_BUNDLE_ID gives a test build its own identity, so macOS never mistakes it for yours.
bundle_id="${INTERNLY_BUNDLE_ID:-local.internly.mac}"

# Copying over the program of a running app breaks that app, so refuse.
if pgrep -f -- "$app/Contents/MacOS/Internly" > /dev/null; then
    echo "Internly is running from $app. Quit it first, or build elsewhere with INTERNLY_BUILD_DIR." >&2
    exit 1
fi

swift build -c release
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
mkdir -p "$out/Internly.iconset"
swift Scripts/Icon.swift "$out/Internly.iconset" "$app/Contents/Resources/Mark.png"
iconutil -c icns "$out/Internly.iconset" -o "$app/Contents/Resources/Internly.icns"
cp .build/release/Internly "$app/Contents/MacOS/"
cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>Internly</string>
<key>CFBundleIconFile</key><string>Internly.icns</string>
<key>CFBundleName</key><string>Internly</string>
<key>CFBundleIdentifier</key><string>__BUNDLE_ID__</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleVersion</key><string>2</string>
<key>CFBundleShortVersionString</key><string>1.0</string>
<key>LSMinimumSystemVersion</key><string>15.0</string>
<key>NSAppleEventsUsageDescription</key><string>Read recruiting subjects from your Gmail account in Mail to track application updates locally.</string>
</dict></plist>
PLIST
sed -i '' "s/__BUNDLE_ID__/$bundle_id/" "$app/Contents/Info.plist"
# The scraper service: its own Python, signed piece by piece before the whole app is signed.
if [ "${INTERNLY_SKIP_SERVICE:-0}" = 1 ]; then
    rm -rf "$app/Contents/Resources/service"
    echo "Skipping the scraper service. The app will use its built-in scanner."
else
    Scripts/bundle-service.sh "$app"
fi

codesign --force --sign "$identity" "$app"
codesign --verify --deep --strict "$app"
echo "Built $app ($(du -sh "$app" | cut -f1))"
