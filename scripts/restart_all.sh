#!/bin/sh
# Restarts the local CosyVoice, Qwen3-TTS and denoise services in the background.
# Also deletes generated audio on every run; saved voices are kept.
# Usage: sh scripts/restart_all.sh
set -u

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
LOG_DIR="${ROOT_DIR}/output/logs"
START_TIMEOUT=60
FAILED=0

COSYVOICE_PORT="${COSYVOICE_PORT:-8010}"
QWEN3_TTS_PORT="${QWEN3_TTS_PORT:-8011}"
DENOISE_PORT="${DENOISE_PORT:-8012}"
export COSYVOICE_PORT QWEN3_TTS_PORT DENOISE_PORT

start_service() {
	module="$1"
	label="$2"
	port="$3"
	if [ ! -x "${ROOT_DIR}/${module}/.venv/bin/python" ]; then
		echo "[失败]   ${label} 缺少运行环境 ${module}/.venv" >&2
		return
	fi
	if lsof -nP -iTCP:"${port}" -sTCP:LISTEN >/dev/null 2>&1; then
		echo "[失败]   ${label} 的端口 ${port} 被其他程序占用" >&2
		return
	fi
	nohup sh "${ROOT_DIR}/${module}/scripts/start_server.sh" >"${LOG_DIR}/${module}.log" 2>&1 </dev/null &
	eval "PID_${module}=$!"
}

wait_service() {
	module="$1"
	label="$2"
	port="$3"
	eval "pid=\${PID_${module}:-}"
	if [ -z "${pid}" ]; then
		FAILED=1
		return
	fi
	waited=0
	while [ "${waited}" -lt "${START_TIMEOUT}" ] && kill -0 "${pid}" 2>/dev/null; do
		if curl -fs --noproxy '*' -m 2 -o /dev/null "http://127.0.0.1:${port}/health"; then
			echo "[已启动] ${label}（端口 ${port}）"
			return
		fi
		sleep 1
		waited=$((waited + 1))
	done
	echo "[失败]   ${label} 没有正常启动，日志：output/logs/${module}.log" >&2
	tail -n 5 "${LOG_DIR}/${module}.log" >&2
	FAILED=1
}

sh "${ROOT_DIR}/scripts/stop_all.sh" || exit 1
mkdir -p "${LOG_DIR}"

# Clean while nothing is running, so no file in use is deleted. A failed cleanup is reported but does not block startup.
sh "${ROOT_DIR}/scripts/clean_cache.sh"

# Start all services together, then wait for each one to answer.
start_service cosyvoice "CosyVoice 3" "${COSYVOICE_PORT}"
start_service qwen3_tts "Qwen3-TTS" "${QWEN3_TTS_PORT}"
start_service audio_denoise "AI 降噪" "${DENOISE_PORT}"
wait_service cosyvoice "CosyVoice 3" "${COSYVOICE_PORT}"
wait_service qwen3_tts "Qwen3-TTS" "${QWEN3_TTS_PORT}"
wait_service audio_denoise "AI 降噪" "${DENOISE_PORT}"

if [ "${FAILED}" -eq 0 ]; then
	echo "全部启动完成，打开页面：http://127.0.0.1:${COSYVOICE_PORT}/"
fi
exit "${FAILED}"
