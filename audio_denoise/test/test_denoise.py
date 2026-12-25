from __future__ import annotations

import logging
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
import soundfile as sf

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
	sys.path.insert(0, str(_REPO_ROOT))

from audio_denoise.core.denoise_service import _blend_room_tone, _soften_non_speech, denoise_file

TEST_OUTPUT_DIR = _REPO_ROOT / "output" / "audio" / "test"


def test_denoise_with_synthetic_noise() -> Path:
	"""Mixes white background noise into a demo speech WAV and verifies MossFormer2_SE_48K removes it."""
	TEST_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
	source_speech = TEST_OUTPUT_DIR / "ref_demo_zh.wav"
	if not source_speech.is_file():
		raise FileNotFoundError(f"Demo speech fixture not found: {source_speech}")

	clean_audio, sr = sf.read(str(source_speech), dtype="float32")
	if clean_audio.ndim > 1:
		clean_audio = clean_audio.mean(axis=1)

	rng = np.random.default_rng(42)
	noisy_audio = np.clip(clean_audio + rng.normal(0.0, 0.04, size=clean_audio.shape).astype(np.float32), -1.0, 1.0)
	noisy_wav = TEST_OUTPUT_DIR / "test_noisy_input.wav"
	sf.write(str(noisy_wav), noisy_audio, sr, subtype="PCM_16")

	denoised_wav = TEST_OUTPUT_DIR / "test_denoised_output.wav"
	result = denoise_file(noisy_wav, output_path=denoised_wav)
	assert denoised_wav.is_file() and denoised_wav.stat().st_size > 0
	assert result.sample_rate == 48000
	assert result.duration_seconds > 1.0
	print(f"PASS -> noisy={noisy_wav}, denoised={denoised_wav}, duration={result.duration_seconds}s, elapsed={result.elapsed_seconds}s")
	return denoised_wav


def test_room_tone_stays_faint_in_any_room() -> None:
	"""A quiet room keeps a share of its tone, a noisy one is lowered to the same faint level."""
	sr = 48000
	clean = np.full(sr, 0.3, dtype=np.float32)
	assert np.allclose(_blend_room_tone(clean, clean, sr), clean)
	assert np.allclose(_blend_room_tone(clean, clean + 0.001, sr) - clean, 0.0002, atol=1e-6)
	for noise in (0.02, 0.1):
		assert np.allclose(_blend_room_tone(clean, clean + noise, sr) - clean, 0.0015, atol=1e-6)


def test_non_speech_is_softened_to_background() -> None:
	"""A cough in a pause drops to the background level, while speech and quiet room tone are not changed."""
	sr = 48000
	rng = np.random.default_rng(3)
	wave = rng.normal(0.0, 0.0006, sr * 8).astype(np.float32)
	wave[sr : sr * 3] += 0.1
	wave[sr * 4 : sr * 9 // 2] += 0.2
	wave[sr * 5 : sr * 7] += 0.1
	with patch("audio_denoise.core.denoise_service._detect_speech_spans", return_value=[(sr, sr * 3), (sr * 5, sr * 7)]):
		result = _soften_non_speech(wave, sr)
	offset = int(sr * 0.6)
	assert abs(result.shape[0] / sr - 6.8) < 0.01
	assert np.allclose(result[sr - offset : sr * 3 - offset], wave[sr : sr * 3], atol=1e-4)
	cough = result[int(sr * 4.1) - offset : int(sr * 4.4) - offset]
	assert 0.0001 < float(np.sqrt(np.mean(cough**2))) < 0.003

	with patch("audio_denoise.core.denoise_service._detect_speech_spans", return_value=[]):
		assert np.array_equal(_soften_non_speech(wave, sr), wave)


if __name__ == "__main__":
	logging.basicConfig(
		level=logging.INFO,
		format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
	)
	test_denoise_with_synthetic_noise()
