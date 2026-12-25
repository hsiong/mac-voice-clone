#!/bin/sh
# Stops the local CosyVoice, Qwen3-TTS and denoise services of this project.
# Usage: sh scripts/stop_all.sh
set -u

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
STOP_TIMEOUT=10
FAILED=0

# Matches only Python processes running this project's own server file.
find_pids() {
	pgrep -f "[Pp]ython[^ ]* ${ROOT_DIR}/$1/api/server.py" || true
}

stop_service() {
	module="$1"
	label="$2"
	pids="$(find_pids "${module}")"
	if [ -z "${pids}" ]; then
		echo "[未运行] ${label}"
		return
	fi

	kill ${pids} 2>/dev/null
	waited=0
	while [ -n "$(find_pids "${module}")" ] && [ "${waited}" -lt "${STOP_TIMEOUT}" ]; do
		sleep 1
		waited=$((waited + 1))
	done

	# Force quit only when the service ignored the normal stop request.
	pids="$(find_pids "${module}")"
	if [ -n "${pids}" ]; then
		kill -9 ${pids} 2>/dev/null
		sleep 1
	fi

	if [ -n "$(find_pids "${module}")" ]; then
		echo "[失败]   ${label} 无法停止" >&2
		FAILED=1
	else
		echo "[已停止] ${label}"
	fi
}

stop_service cosyvoice "CosyVoice 3"
stop_service qwen3_tts "Qwen3-TTS"
stop_service audio_denoise "AI 降噪"
exit "${FAILED}"
