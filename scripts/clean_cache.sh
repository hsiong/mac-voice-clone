#!/bin/sh
# Deletes generated speech, denoised recordings and test audio of this project. Saved voices are never touched.
# Usage: sh scripts/clean_cache.sh
set -u

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)" || exit 1
AUDIO_DIR="${ROOT_DIR}/output/audio"
FAILED=0

# Empties one folder but keeps the folder itself, so running services can go on writing to it.
clean_dir() {
	target="${AUDIO_DIR}/$1"
	label="$2"
	# A linked folder may point outside the project, so it is left alone.
	if [ -L "${target}" ] || [ ! -d "${target}" ]; then
		echo "[跳过]   ${label}：没有这个文件夹"
		return
	fi
	count="$(find "${target}" -type f | wc -l | tr -d ' ')"
	if [ "${count}" -eq 0 ]; then
		echo "[无需清理] ${label}"
		return
	fi
	size="$(du -sh "${target}" | cut -f1 | tr -d ' ')"
	if find "${target}" -mindepth 1 -delete; then
		echo "[已清理] ${label}：${count} 个文件，${size}"
	else
		echo "[失败]   ${label} 没有清理干净：${target}" >&2
		FAILED=1
	fi
}

# Only these folders are cleaned; output/audio/voices is left out on purpose.
clean_dir cosyvoice "原声还原的语音"
clean_dir qwen3_tts "音色美化的语音"
clean_dir denoise "降噪后的录音"
clean_dir test "测试音频"

if [ "${FAILED}" -eq 0 ]; then
	echo "清理完成，保存的声音没有改动。"
fi
exit "${FAILED}"
