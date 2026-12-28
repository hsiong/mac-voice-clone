from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
	sys.path.insert(0, str(_REPO_ROOT))

from cosyvoice.core.tts_service import (
	FEATURE_FILENAME,
	_format_cosyvoice3_instruct_text,
	_is_feature_current,
	register_voice,
	synthesize_speech,
)
from cosyvoice.model.req import RegisterVoiceReq, SynthesizeReq

TEST_OUTPUT_DIR = _REPO_ROOT / "output" / "audio" / "test"
DEFAULT_VOICE_ID = "demo_zh"
DEFAULT_REF_TEXT = "你好，这是一段用于测试中文声音复刻效果的参考语音，语速平稳，吐字清晰。"
DEFAULT_SYNTH_TEXT = "现在，只需对智能助手说一句话，原本一小时的人工整理，三十秒即可自动完成并输出合规汇报。"


def _ensure_demo_reference_wav(target_wav: Path, ref_text: str) -> Path:
	"""Generates a clean 24kHz mono Chinese reference WAV via macOS say when no custom recording is supplied."""
	if target_wav.exists() and target_wav.stat().st_size > 0:
		return target_wav

	target_wav.parent.mkdir(parents=True, exist_ok=True)
	aiff_path = target_wav.with_suffix(".aiff")
	subprocess.run(
		["say", "-v", "Tingting", "-o", str(aiff_path), ref_text],
		check=True,
		timeout=30,
	)
	subprocess.run(
		[
			"ffmpeg",
			"-y",
			"-i",
			str(aiff_path),
			"-ac",
			"1",
			"-ar",
			"24000",
			str(target_wav),
		],
		stdout=subprocess.DEVNULL,
		stderr=subprocess.DEVNULL,
		check=True,
		timeout=30,
	)
	aiff_path.unlink(missing_ok=True)
	return target_wav


def test_two_stage_voice_profile_and_synthesis() -> Path:
	"""Verifies stage 1 (persist speaker safetensors) and stage 2 (synthesize by voice_id)."""
	ref_wav = _ensure_demo_reference_wav(TEST_OUTPUT_DIR / "ref_demo_zh.wav", DEFAULT_REF_TEXT)

	profile = register_voice(
		RegisterVoiceReq(
			voice_id=DEFAULT_VOICE_ID,
			display_name="中文测试音色",
			ref_audio=str(ref_wav),
			ref_text=DEFAULT_REF_TEXT,
		)
	)
	feature_file = Path(profile.feature_path)
	assert feature_file.is_file() and feature_file.stat().st_size > 0, f"Missing feature file: {feature_file}"

	result = synthesize_speech(
		SynthesizeReq(
			voice_id=DEFAULT_VOICE_ID,
			text=DEFAULT_SYNTH_TEXT,
			output_path=str(TEST_OUTPUT_DIR / "cosyvoice3_profile_synth_zh.wav"),
		)
	)
	wav_file = Path(result.audio_path)
	assert wav_file.is_file(), f"Synthesized WAV not found: {wav_file}"
	assert result.sample_rate == 24000, f"Unexpected sample rate: {result.sample_rate}"
	assert result.duration_seconds > 1.0, f"Audio too short: {result.duration_seconds}s"
	print(
		f"PASS -> voice_id={profile.voice_id}, features={feature_file}, "
		f"wav={wav_file}, duration={result.duration_seconds}s, elapsed={result.elapsed_seconds}s"
	)
	return wav_file


def test_feature_is_rebuilt_after_voice_is_re_recorded(tmp_path: Path) -> None:
	"""Features older than the shared reference audio must not be reused."""
	ref_wav = tmp_path / "ref.wav"
	feature_path = tmp_path / FEATURE_FILENAME
	ref_wav.write_bytes(b"first take")
	assert not _is_feature_current(feature_path, ref_wav)

	feature_path.write_bytes(b"features")
	os.utime(ref_wav, ns=(1_000, 1_000))
	os.utime(feature_path, ns=(2_000, 2_000))
	assert _is_feature_current(feature_path, ref_wav)

	os.utime(ref_wav, ns=(3_000, 3_000))
	assert not _is_feature_current(feature_path, ref_wav)


def test_instruction_carries_the_trained_prefix_once() -> None:
	"""An instruction without the trained prefix would be read aloud instead of setting the tone."""
	expected = "You are a helpful assistant. 请非常开心地说一句话。"
	assert _format_cosyvoice3_instruct_text("请非常开心地说一句话。") == expected
	assert _format_cosyvoice3_instruct_text(f"{expected}<|endofprompt|>") == expected
	assert _format_cosyvoice3_instruct_text("  ") is None


if __name__ == "__main__":
	logging.basicConfig(
		level=logging.INFO,
		format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
	)
	test_two_stage_voice_profile_and_synthesis()
