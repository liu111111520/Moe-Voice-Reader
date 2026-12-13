#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

PYTHON_BIN="${PYTHON_BIN:-python3}"
if [ -x "$PROJECT_DIR/.venv-desktop/bin/python" ] && [ "${PYTHON_BIN}" = "python3" ]; then
  PYTHON_BIN="$PROJECT_DIR/.venv-desktop/bin/python"
fi

RUN_GUI=()
if [ -z "${DISPLAY:-}" ] && command -v xvfb-run >/dev/null 2>&1; then
  RUN_GUI=(xvfb-run -a -s "-screen 0 1280x1024x24")
fi

"${RUN_GUI[@]}" "$PYTHON_BIN" scripts/make_icon.py

rm -rf "$PROJECT_DIR/dist/MoeVoiceReader"
"$PYTHON_BIN" -m PyInstaller --clean --noconfirm \
  --distpath "$PROJECT_DIR/dist" \
  --workpath "$PROJECT_DIR/build" \
  FishVoiceReader.spec

APP_BIN="$PROJECT_DIR/dist/MoeVoiceReader/MoeVoiceReader"
mkdir -p "$PROJECT_DIR/build"
QT_MEDIA_BACKEND="${QT_MEDIA_BACKEND:-ffmpeg}" "${RUN_GUI[@]}" "$APP_BIN" --self-check "$PROJECT_DIR/build/linux-self-check.json" || {
  cat "$PROJECT_DIR/build/linux-self-check.json" 2>/dev/null || true
  exit 1
}
"$PYTHON_BIN" -c 'import json, sys; r = json.load(open("build/linux-self-check.json", encoding="utf-8")); print("Linux self-check passed:", r["passed"]); sys.exit(0 if r.get("passed") else 1)'

ARCH="$(uname -m)"
STAGE_ROOT="$PROJECT_DIR/build/linux-stage"
PKG_DIR="$STAGE_ROOT/Moe-Voice-Reader-Linux"
rm -rf "$STAGE_ROOT"
mkdir -p "$PKG_DIR" "$PROJECT_DIR/dist/installer"

cp -a "$PROJECT_DIR/dist/MoeVoiceReader" "$PKG_DIR/"
cp "$PROJECT_DIR/assets/reader.png" "$PKG_DIR/moe-voice-reader.png"
cp "$PROJECT_DIR/LICENSE" "$PKG_DIR/LICENSE"
cp "$PROJECT_DIR/installer/THIRD-PARTY-NOTICES.txt" "$PKG_DIR/THIRD-PARTY-NOTICES.txt"

cat > "$PKG_DIR/install.sh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="${HOME}/.local/opt/moe-voice-reader"
BIN_DIR="${HOME}/.local/bin"
DESKTOP_DIR="${HOME}/.local/share/applications"
ICON_DIR="${HOME}/.local/share/icons/hicolor/256x256/apps"

rm -rf "$APP_DIR"
mkdir -p "$APP_DIR" "$BIN_DIR" "$DESKTOP_DIR" "$ICON_DIR"
cp -a "$SRC_DIR/MoeVoiceReader/"* "$APP_DIR/"
cp "$SRC_DIR/moe-voice-reader.png" "$ICON_DIR/moe-voice-reader.png"

cat > "$BIN_DIR/moe-voice-reader" <<WRAPPER
#!/usr/bin/env bash
export QT_MEDIA_BACKEND="\${QT_MEDIA_BACKEND:-ffmpeg}"
exec "$APP_DIR/MoeVoiceReader" "\$@"
WRAPPER
chmod +x "$BIN_DIR/moe-voice-reader"

cat > "$DESKTOP_DIR/moe-voice-reader.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Moe Voice Reader
Name[zh_CN]=萌音朗读助手
Comment=Read clipboard text aloud with Fish Audio s3-pro-free
Exec=$BIN_DIR/moe-voice-reader
Icon=moe-voice-reader
Terminal=false
Categories=AudioVideo;Utility;
StartupNotify=true
DESKTOP

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$DESKTOP_DIR" || true
fi
echo "安装完成！运行：moe-voice-reader"
EOF
chmod +x "$PKG_DIR/install.sh"

TAR_NAME="Moe-Voice-Reader-Linux-${ARCH}.tar.gz"
TAR_OUT="$PROJECT_DIR/dist/installer/$TAR_NAME"
rm -f "$TAR_OUT"
tar -C "$STAGE_ROOT" -czf "$TAR_OUT" "Moe-Voice-Reader-Linux"

(
  cd "$PROJECT_DIR/dist/installer"
  sha256sum "$TAR_NAME" > "SHA256SUMS-linux.txt"
)
echo "Built: $TAR_OUT"
