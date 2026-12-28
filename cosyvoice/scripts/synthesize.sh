#!/bin/sh
# Standalone CosyVoice3 synthesis script using a persisted voice_id.
# Usage: sh cosyvoice/scripts/synthesize.sh <voice_id> <text> [output_wav] [instruct_text] [speed]
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MODULE_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
PYTHON_BIN="${MODULE_DIR}/.venv/bin/python"

if [ $# -lt 2 ]; then
	echo "Usage: sh $0 <voice_id> <text> [output_wav] [instruct_text] [speed]" >&2
	exit 2
fi

VOICE_ID="$1"
TEXT="$2"
OUT_WAV="${3:-}"
INSTRUCT="${4:-}"
SPEED="${5:-1.0}"

exec "${PYTHON_BIN}" "${SCRIPT_DIR}/cli.py" synthesize \
	--voice-id "${VOICE_ID}" \
	--text "${TEXT}" \
	--out "${OUT_WAV}" \
	--instruct "${INSTRUCT}" \
	--speed "${SPEED}"
