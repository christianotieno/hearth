#!/bin/zsh
# Builds the Hearth screen saver around a wallpaper image, installs it for this user and selects it.
# Usage: install-saver.sh IMAGE.png
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="${1:?usage: install-saver.sh IMAGE.png}"
SAVER="$HOME/Library/Screen Savers/Hearth.saver"

rm -rf "$SAVER"
mkdir -p "$SAVER/Contents/MacOS" "$SAVER/Contents/Resources"
cat > "$SAVER/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleIdentifier</key><string>com.hearth.saver</string>
  <key>CFBundleName</key><string>Hearth</string>
  <key>CFBundleExecutable</key><string>Hearth</string>
  <key>CFBundlePackageType</key><string>BNDL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>NSPrincipalClass</key><string>HearthSaverView</string>
</dict>
</plist>
PLIST
swiftc -O -emit-library -module-name HearthSaver -framework ScreenSaver \
  -o "$SAVER/Contents/MacOS/Hearth" "$ROOT/desktop/hearth-saver.swift"
cp "$IMAGE" "$SAVER/Contents/Resources/wallpaper.png"
codesign --force --sign - "$SAVER"

# macOS keeps a loaded saver in memory, so a rebuilt one needs a fresh process.
killall legacyScreenSaver 2>/dev/null || true
python3 -I "$ROOT/desktop/set-wallpaper.py" --saver "$SAVER"
