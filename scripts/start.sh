#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

VENV_DIR="$PROJECT_DIR/.venv-desktop"
PYTHON_BIN="$VENV_DIR/bin/python"

if [ ! -x "$PYTHON_BIN" ]; then
  if command -v python3.11 >/dev/null 2>&1; then
    BASE_PY="python3.11"
  else
    BASE_PY="python3"
  fi
  echo "正在创建桌面虚拟环境 ($BASE_PY)..."
  "$BASE_PY" -m venv "$VENV_DIR"
  "$PYTHON_BIN" -m pip install --upgrade pip
  "$PYTHON_BIN" -m pip install -r requirements-desktop.txt
fi

exec "$PYTHON_BIN" desktop_main.py --home "$PROJECT_DIR" "$@"
