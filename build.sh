#!/bin/bash
set -eu
cd "$(dirname "$0")"
swift build -c release
app=build/Internly.app
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
mkdir -p build/Internly.iconset
swift Scripts/Icon.swift build/Internly.iconset "$app/Contents/Resources/Mark.png"
iconutil -c icns build/Internly.iconset -o "$app/Contents/Resources/Internly.icns"
cp .build/release/Internly "$app/Contents/MacOS/"
cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>Internly</string>
<key>CFBundleIconFile</key><string>Internly.icns</string>
<key>CFBundleName</key><string>Internly</string>
<key>CFBundleIdentifier</key><string>local.internly.mac</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleVersion</key><string>2</string>
<key>CFBundleShortVersionString</key><string>1.0</string>
<key>LSMinimumSystemVersion</key><string>15.0</string>
<key>NSAppleEventsUsageDescription</key><string>Read recruiting subjects from your Gmail account in Mail to track application updates locally.</string>
</dict></plist>
PLIST
codesign --force --sign - "$app"
codesign --verify --strict "$app"
