#!/bin/sh
# Standalone ClearerVoice MossFormer2_SE_48K audio denoising script.
# Usage: sh audio_denoise/scripts/denoise.sh <input_audio> [output_wav]
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MODULE_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
PYTHON_BIN="${MODULE_DIR}/.venv/bin/python"

if [ $# -lt 1 ]; then
	echo "Usage: sh $0 <input_audio> [output_wav]" >&2
	exit 2
fi

INPUT_AUDIO="$1"
OUTPUT_WAV="${2:-}"

exec "${PYTHON_BIN}" "${SCRIPT_DIR}/cli.py" "${INPUT_AUDIO}" "${OUTPUT_WAV}"
