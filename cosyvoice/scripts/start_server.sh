#!/bin/sh
# Starts the standalone local CosyVoice3 FastAPI server.
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MODULE_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
PYTHON_BIN="${MODULE_DIR}/.venv/bin/python"

exec "${PYTHON_BIN}" "${MODULE_DIR}/api/server.py"
