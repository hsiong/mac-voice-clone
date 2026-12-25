from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
	sys.path.insert(0, str(_REPO_ROOT))

from qwen3_tts.core.tts_service import FEATURE_FILENAME, _is_feature_current, register_voice, synthesize_speech
from qwen3_tts.model.req import RegisterVoiceReq, SynthesizeReq

TEST_OUTPUT_DIR = _REPO_ROOT / "output" / "audio" / "test"
DEFAULT_VOICE_ID = "demo_zh"
DEFAULT_REF_TEXT = "你好，这是一段用于测试中文声音复刻效果的参考语音，语速平稳，吐字清晰。"
DEFAULT_SYNTH_TEXT = "现在，只需对智能助手说一句话，原本一小时的人工整理，三十秒即可自动完成并输出合规汇报。"


def test_qwen3_tts_voice_profile_and_synthesis() -> Path:
	"""Verifies Qwen3-TTS speaker feature persistence and Chinese voice cloning synthesis."""
	ref_wav = _REPO_ROOT / "output" / "audio" / "voices" / DEFAULT_VOICE_ID / "ref.wav"
	if not ref_wav.is_file():
		ref_wav = TEST_OUTPUT_DIR / "ref_demo_zh.wav"
	if not ref_wav.is_file():
		raise FileNotFoundError(f"Demo reference WAV not found: {ref_wav}")

	profile = register_voice(
		RegisterVoiceReq(
			voice_id=DEFAULT_VOICE_ID,
			display_name="默认中文测试音色",
			ref_audio=str(ref_wav),
			ref_text=DEFAULT_REF_TEXT,
		)
	)
	feature_file = Path(profile.feature_path)
	assert feature_file.is_file() and feature_file.stat().st_size > 0

	result = synthesize_speech(
		SynthesizeReq(
			voice_id=DEFAULT_VOICE_ID,
			text=DEFAULT_SYNTH_TEXT,
			output_path=str(TEST_OUTPUT_DIR / "qwen3_tts_demo_zh.wav"),
		)
	)
	wav_file = Path(result.audio_path)
	assert wav_file.is_file() and wav_file.stat().st_size > 0
	assert result.sample_rate == 24000
	assert result.duration_seconds > 1.0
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


if __name__ == "__main__":
	logging.basicConfig(
		level=logging.INFO,
		format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
	)
	test_qwen3_tts_voice_profile_and_synthesis()
