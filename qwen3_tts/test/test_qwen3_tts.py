from __future__ import annotations

import contextlib
import io
import json
import logging
import math
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import soundfile as sf
from pydantic import ValidationError

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
	sys.path.insert(0, str(_REPO_ROOT))

from qwen3_tts.core import tts_service
from qwen3_tts.core.tts_service import (
	FEATURE_FILENAME,
	_apply_speed_change,
	_build_atempo_filter,
	_is_feature_current,
	register_voice,
	synthesize_speech,
)
from qwen3_tts.model.req import RegisterVoiceReq, SynthesizeReq
from qwen3_tts.model.vo import SynthesizeVo
from qwen3_tts.scripts import cli as qwen3_cli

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


def _write_sine_wav(path: Path, duration_seconds: float = 2.0, sample_rate: int = 24000, freq_hz: float = 440.0) -> Path:
	"""Writes a synthetic mono PCM_16 sine wave WAV file for isolated audio tests."""
	num_samples = int(round(duration_seconds * sample_rate))
	t = np.arange(num_samples, dtype=np.float32) / float(sample_rate)
	waveform = (0.3 * np.sin(2.0 * np.pi * freq_hz * t)).astype(np.float32)
	sf.write(str(path), waveform, sample_rate, subtype="PCM_16")
	return path


class TestQwen3TtsSpeed(unittest.TestCase):
	"""Standalone unit tests for Qwen3-TTS speed validation, ffmpeg atempo processing, and CLI parsing."""

	def test_build_atempo_filter_boundaries(self) -> None:
		cases = {
			0.3: "atempo=0.5,atempo=0.6",
			0.5: "atempo=0.5",
			1.0: "atempo=1",
			1.25: "atempo=1.25",
			2.0: "atempo=2",
			2.5: "atempo=2,atempo=1.25",
		}
		for speed, expected in cases.items():
			with self.subTest(speed=speed):
				filter_expr = _build_atempo_filter(speed)
				self.assertEqual(filter_expr, expected)
				parts = filter_expr.split(",")
				factors = [float(part.split("=", 1)[1]) for part in parts]
				for factor in factors:
					self.assertGreaterEqual(factor, 0.5)
					self.assertLessEqual(factor, 2.0)
				self.assertAlmostEqual(math.prod(factors), speed, places=5)

		for bad_speed in (0.0, -0.5, float("nan"), float("inf"), True):
			with self.subTest(bad_speed=bad_speed):
				with self.assertRaises(ValueError):
					_build_atempo_filter(bad_speed)

	def test_synthesize_req_speed_validation(self) -> None:
		default_req = SynthesizeReq(text="你好")
		self.assertEqual(default_req.speed, 1.0)

		for valid_speed in (0.26, 0.5, 1.0, 1.35, 2.0, 2.5):
			with self.subTest(valid_speed=valid_speed):
				req = SynthesizeReq(text="你好", speed=valid_speed)
				self.assertAlmostEqual(req.speed, valid_speed)

		for invalid_speed in (0.25, 0.0, -1.0, 2.51, float("nan"), float("inf")):
			with self.subTest(invalid_speed=invalid_speed):
				with self.assertRaises(ValidationError):
					SynthesizeReq(text="你好", speed=invalid_speed)

	def test_apply_speed_change_with_ffmpeg(self) -> None:
		sample_rate = 24000
		source_duration = 2.0
		with tempfile.TemporaryDirectory(prefix="qwen3-speed-test-") as tmp_dir:
			tmp_path = Path(tmp_dir)
			src_wav = _write_sine_wav(tmp_path / "src.wav", duration_seconds=source_duration, sample_rate=sample_rate)

			for speed in (1.5, 0.4, 2.5):
				with self.subTest(speed=speed):
					out_wav = tmp_path / f"out_{speed}.wav"
					duration = _apply_speed_change(src_wav, out_wav, speed=speed, sample_rate=sample_rate)
					self.assertTrue(out_wav.is_file())
					info = sf.info(str(out_wav))
					self.assertEqual(info.samplerate, sample_rate)
					self.assertEqual(info.channels, 1)
					self.assertEqual(info.subtype, "PCM_16")
					self.assertAlmostEqual(duration, round(float(info.duration), 3), places=3)
					expected_duration = source_duration / speed
					self.assertLess(abs(duration - expected_duration), 0.1)

	def test_synthesize_speech_speed_paths(self) -> None:
		sample_rate = 24000
		source_duration = 2.0
		t = np.arange(int(sample_rate * source_duration), dtype=np.float32) / float(sample_rate)
		fake_audio = (0.25 * np.sin(2.0 * np.pi * 330.0 * t)).astype(np.float32)

		class _FakeModel:
			def __init__(self) -> None:
				self.sample_rate = sample_rate
				self._icl_cache: dict[object, object] = {}

			def generate(self, **_kwargs: object):
				yield types.SimpleNamespace(audio=fake_audio, sample_rate=sample_rate)

		with tempfile.TemporaryDirectory(prefix="qwen3-synth-speed-") as tmp_dir:
			tmp_path = Path(tmp_dir)
			ref_wav = _write_sine_wav(tmp_path / "ref.wav", duration_seconds=1.0, sample_rate=sample_rate)
			out_normal = tmp_path / "normal.wav"
			out_fast = tmp_path / "fast.wav"

			with (
				mock.patch.object(tts_service, "_get_loaded_model", return_value=_FakeModel()),
				mock.patch.object(tts_service, "_load_wav_as_mx_array", return_value=fake_audio),
				mock.patch.object(tts_service, "resolve_output_dir", return_value=tmp_path),
			):
				with mock.patch.object(tts_service, "_apply_speed_change", wraps=_apply_speed_change) as spy_speed:
					normal_vo = synthesize_speech(
						SynthesizeReq(
							text="测试默认语速",
							ref_audio=str(ref_wav),
							speed=1.0,
							output_path=str(out_normal),
						)
					)
					self.assertEqual(spy_speed.call_count, 0)
					self.assertTrue(out_normal.is_file())
					self.assertEqual(normal_vo.sample_rate, sample_rate)
					self.assertAlmostEqual(normal_vo.duration_seconds, source_duration, places=2)

					fast_vo = synthesize_speech(
						SynthesizeReq(
							text="测试加速语速",
							ref_audio=str(ref_wav),
							speed=1.5,
							output_path=str(out_fast),
						)
					)
					self.assertEqual(spy_speed.call_count, 1)
					self.assertTrue(out_fast.is_file())
					self.assertEqual(fast_vo.sample_rate, sample_rate)
					expected_fast = source_duration / 1.5
					self.assertLess(abs(fast_vo.duration_seconds - expected_fast), 0.1)
					self.assertAlmostEqual(fast_vo.duration_seconds, round(float(sf.info(str(out_fast)).duration), 3), places=3)

	def test_cli_parses_speed_argument(self) -> None:
		parser = qwen3_cli.build_parser()
		default_args = parser.parse_args(["synthesize", "--voice-id", "demo", "--text", "你好"])
		self.assertEqual(default_args.speed, 1.0)

		custom_args = parser.parse_args(["synthesize", "--voice-id", "demo", "--text", "你好", "--speed", "1.35"])
		self.assertAlmostEqual(custom_args.speed, 1.35)

		captured: list[SynthesizeReq] = []

		def _fake_synthesize(req: SynthesizeReq) -> SynthesizeVo:
			captured.append(req)
			return SynthesizeVo(
				voice_id=req.voice_id or "demo",
				audio_path="/tmp/fake.wav",
				audio_url="",
				sample_rate=24000,
				duration_seconds=1.2,
				elapsed_seconds=0.1,
				model_id="test-model",
			)

		stdout_buf = io.StringIO()
		with (
			mock.patch.object(qwen3_cli.tts_service, "synthesize_speech", side_effect=_fake_synthesize),
			contextlib.redirect_stdout(stdout_buf),
		):
			qwen3_cli.run_cli(["synthesize", "--voice-id", "demo", "--text", "你好", "--speed", "1.25"])

		self.assertEqual(len(captured), 1)
		self.assertAlmostEqual(captured[0].speed, 1.25)
		parsed_out = json.loads(stdout_buf.getvalue())
		self.assertEqual(parsed_out["voice_id"], "demo")


if __name__ == "__main__":
	logging.basicConfig(
		level=logging.INFO,
		format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
	)
	test_qwen3_tts_voice_profile_and_synthesis()
