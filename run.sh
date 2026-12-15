#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

PY_CMD="python3"
if ! command -v "$PY_CMD" >/dev/null 2>&1; then
  PY_CMD="python"
fi

if [ ! -x ".venv/bin/python" ]; then
  echo "[Setup] Creating Python virtual environment..."
  "$PY_CMD" -m venv .venv
fi

if ! ".venv/bin/python" -c "import requests, bs4" >/dev/null 2>&1; then
  echo "[Setup] Installing required packages..."
  ".venv/bin/python" -m pip install -q -r requirements.txt
fi

".venv/bin/python" main.py --interactive
