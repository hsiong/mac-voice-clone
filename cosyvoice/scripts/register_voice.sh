#!/bin/sh
# Standalone CosyVoice3 speaker registration script.
# Usage: sh cosyvoice/scripts/register_voice.sh <voice_id> <ref_audio> [ref_text] [display_name]
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MODULE_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
PYTHON_BIN="${MODULE_DIR}/.venv/bin/python"

if [ $# -lt 2 ]; then
	echo "Usage: sh $0 <voice_id> <ref_audio> [ref_text] [display_name]" >&2
	exit 2
fi

VOICE_ID="$1"
REF_AUDIO="$2"
REF_TEXT="${3:-}"
DISPLAY_NAME="${4:-}"

exec "${PYTHON_BIN}" "${SCRIPT_DIR}/cli.py" register \
	--voice-id "${VOICE_ID}" \
	--ref-audio "${REF_AUDIO}" \
	--ref-text "${REF_TEXT}" \
	--display-name "${DISPLAY_NAME}"
