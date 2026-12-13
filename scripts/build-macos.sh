#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

PYTHON_BIN="${PYTHON_BIN:-python3}"
if [ -x "$PROJECT_DIR/.venv-desktop/bin/python" ] && [ "${PYTHON_BIN}" = "python3" ]; then
  PYTHON_BIN="$PROJECT_DIR/.venv-desktop/bin/python"
fi

"$PYTHON_BIN" scripts/make_icon.py

ICONSET_DIR="$PROJECT_DIR/build/MoeVoiceReader.iconset"
rm -rf "$ICONSET_DIR"
mkdir -p "$ICONSET_DIR"
SRC_PNG="$PROJECT_DIR/assets/reader.png"

if command -v sips >/dev/null 2>&1 && command -v iconutil >/dev/null 2>&1; then
  for sz in 16 32 128 256 512; do
    sips -z "$sz" "$sz" "$SRC_PNG" --out "$ICONSET_DIR/icon_${sz}x${sz}.png" >/dev/null
    sz2=$((sz * 2))
    sips -z "$sz2" "$sz2" "$SRC_PNG" --out "$ICONSET_DIR/icon_${sz}x${sz}@2x.png" >/dev/null
  done
  iconutil -c icns "$ICONSET_DIR" -o "$PROJECT_DIR/assets/reader.icns" || rm -f "$PROJECT_DIR/assets/reader.icns"
fi

rm -rf "$PROJECT_DIR/dist/MoeVoiceReader" "$PROJECT_DIR/dist/MoeVoiceReader.app"
"$PYTHON_BIN" -m PyInstaller --clean --noconfirm \
  --distpath "$PROJECT_DIR/dist" \
  --workpath "$PROJECT_DIR/build" \
  FishVoiceReader.spec

APP_BIN="$PROJECT_DIR/dist/MoeVoiceReader.app/Contents/MacOS/MoeVoiceReader"
mkdir -p "$PROJECT_DIR/build"
"$APP_BIN" --self-check "$PROJECT_DIR/build/macos-self-check.json"
"$PYTHON_BIN" -c 'import json, sys; r = json.load(open("build/macos-self-check.json", encoding="utf-8")); print("macOS self-check passed:", r["passed"]); sys.exit(0 if r.get("passed") else 1)'

DMG_STAGE="$PROJECT_DIR/build/dmg-stage"
rm -rf "$DMG_STAGE"
mkdir -p "$DMG_STAGE" "$PROJECT_DIR/dist/installer"
cp -R "$PROJECT_DIR/dist/MoeVoiceReader.app" "$DMG_STAGE/"
ln -s /Applications "$DMG_STAGE/Applications"

DMG_OUT="$PROJECT_DIR/dist/installer/Moe-Voice-Reader-macOS.dmg"
rm -f "$DMG_OUT"
for attempt in 1 2 3; do
  if hdiutil create -volname "Moe Voice Reader" -srcfolder "$DMG_STAGE" -ov -format UDZO "$DMG_OUT"; then
    break
  fi
  echo "hdiutil retry $attempt..."
  sleep 3
done
test -f "$DMG_OUT"

(
  cd "$PROJECT_DIR/dist/installer"
  shasum -a 256 "Moe-Voice-Reader-macOS.dmg" > "SHA256SUMS-macos.txt"
)
echo "Built: $DMG_OUT"
