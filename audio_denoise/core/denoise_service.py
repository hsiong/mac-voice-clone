from __future__ import annotations

import concurrent.futures
import logging
import os
import subprocess
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import requests
import soundfile as sf

from audio_denoise.config import settings
from audio_denoise.model.vo import DenoiseVo, HealthVo

logger = logging.getLogger("audio_denoise.core")

DEFAULT_MODEL_NAME = "MossFormer2_SE_48K"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8012
TARGET_SAMPLE_RATE = 48000
MODULE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = MODULE_ROOT.parent
DEFAULT_OUTPUT_DIR = REPO_ROOT / "output" / "audio" / "denoise"
# Room tone kept after denoising: at most this share of the noise, and never above this level (about -56 dB).
ROOM_TONE_MAX_RATIO = 0.2
ROOM_TONE_LEVEL = 0.0015
ROOM_TONE_FRAME_SECONDS = 0.1
# Speech-only filtering: detector input format, score limits, and the audio kept around each spoken part.
VOICE_SAMPLE_RATE = 16000
VOICE_FRAME_SAMPLES = 512
VOICE_THRESHOLD = 0.5
VOICE_CONFIDENT_SCORE = 0.9
VOICE_MIN_PAUSE_MS = 250
# Short enough to keep a single spoken character between two pauses.
VOICE_MIN_SPEECH_MS = 90
VOICE_LEAD_SECONDS = 0.12
VOICE_TAIL_SECONDS = 0.15
VOICE_FADE_SECONDS = 0.08
VOICE_EDGE_SECONDS = 0.4
VOICE_LEVEL_FRAME_SECONDS = 0.02
# Allowed background level (linear amplitude, about -68 to -58 dB) that non-speech sounds are lowered to.
VOICE_BACKGROUND_RANGE = (0.0004, 0.0012)
CHECKPOINTS_ROOT = MODULE_ROOT / "checkpoints"
MODELSCOPE_DIRECT_PROXIES = {"http": None, "https": None}

_MODEL_LOCK = threading.Lock()
_CLEARVOICE_INSTANCE: Any | None = None
_VOICE_DETECTOR: Any = None
_LOADED_MODEL_NAME: str | None = None


def log_effective_config() -> None:
	"""Logs configurable environment keys and recommended values on startup."""
	logger.info("DENOISE_MODEL=%s", resolve_model_name())
	logger.info("DENOISE_HOST=%s", resolve_host())
	logger.info("DENOISE_PORT=%s", resolve_port())
	logger.info("DENOISE_OUTPUT_DIR=%s", resolve_output_dir())


def resolve_model_name() -> str:
	"""Returns the configured ClearerVoice speech enhancement model name."""
	configured = (settings.DENOISE_MODEL or os.environ.get("DENOISE_MODEL") or "").strip()
	return configured or DEFAULT_MODEL_NAME


def resolve_host() -> str:
	"""Returns the configured HTTP server bind host."""
	configured = (settings.DENOISE_HOST or os.environ.get("DENOISE_HOST") or "").strip()
	return configured or DEFAULT_HOST


def resolve_port() -> int:
	"""Returns the configured HTTP server port."""
	raw_port = (settings.DENOISE_PORT or os.environ.get("DENOISE_PORT") or "").strip()
	return int(raw_port) if raw_port else DEFAULT_PORT


def resolve_output_dir() -> Path:
	"""Returns and ensures the output directory for denoised WAV files."""
	raw_dir = (settings.DENOISE_OUTPUT_DIR or os.environ.get("DENOISE_OUTPUT_DIR") or "").strip()
	out_dir = Path(raw_dir).expanduser().resolve() if raw_dir else DEFAULT_OUTPUT_DIR
	out_dir.mkdir(parents=True, exist_ok=True)
	return out_dir


def _download_file_parallel(url: str, dest: Path, expected_size: int, workers: int = 8) -> None:
	"""Downloads a checkpoint file via parallel HTTP Range requests directly from ModelScope CDN."""
	if dest.exists() and expected_size > 0 and dest.stat().st_size == expected_size:
		return

	dest.parent.mkdir(parents=True, exist_ok=True)
	tmp_path = dest.with_suffix(dest.suffix + ".part")

	if expected_size <= 16 * 1024 * 1024:
		resp = requests.get(url, proxies=MODELSCOPE_DIRECT_PROXIES, timeout=(15, 60))
		resp.raise_for_status()
		tmp_path.write_bytes(resp.content)
		tmp_path.replace(dest)
		return

	chunk_size = 8 * 1024 * 1024
	ranges: list[tuple[int, int]] = []
	for start in range(0, expected_size, chunk_size):
		end = min(expected_size - 1, start + chunk_size - 1)
		ranges.append((start, end))

	with open(tmp_path, "wb") as fp:
		fp.truncate(expected_size)

	lock = threading.Lock()
	completed_bytes = 0
	last_log_ts = time.perf_counter()

	def fetch_chunk(byte_range: tuple[int, int]) -> None:
		nonlocal completed_bytes, last_log_ts
		start, end = byte_range
		expected_len = end - start + 1
		for attempt in range(1, 5):
			try:
				with requests.get(
					url,
					headers={"Range": f"bytes={start}-{end}"},
					proxies=MODELSCOPE_DIRECT_PROXIES,
					stream=True,
					timeout=(15, 45),
				) as resp:
					resp.raise_for_status()
					buf = bytearray()
					for piece in resp.iter_content(chunk_size=262144):
						if piece:
							buf.extend(piece)
				if len(buf) != expected_len:
					raise IOError(f"Short chunk {start}-{end}: got {len(buf)} / {expected_len}")
				with lock:
					with open(tmp_path, "r+b") as writer:
						writer.seek(start)
						writer.write(buf)
					completed_bytes += expected_len
					now = time.perf_counter()
					if now - last_log_ts >= 4.0 or completed_bytes >= expected_size:
						pct = completed_bytes * 100.0 / expected_size
						logger.info(
							"Downloading %s: %.1f%% (%.1f / %.1f MB)",
							dest.name,
							pct,
							completed_bytes / 1024 / 1024,
							expected_size / 1024 / 1024,
						)
						last_log_ts = now
				return
			except Exception as exc:
				if attempt == 4:
					raise RuntimeError(f"Failed downloading chunk {start}-{end} of {dest.name}: {exc}") from exc
				time.sleep(1.5 * attempt)

	with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
		futures = [pool.submit(fetch_chunk, r) for r in ranges]
		for future in concurrent.futures.as_completed(futures):
			future.result()

	if tmp_path.stat().st_size != expected_size:
		raise IOError(f"Size mismatch for {dest.name}: {tmp_path.stat().st_size} != {expected_size}")
	tmp_path.replace(dest)


def _ensure_checkpoint_downloaded(model_name: str) -> Path:
	"""Ensures ClearerVoice checkpoint files are downloaded into audio_denoise/checkpoints/<model_name>."""
	ckpt_dir = CHECKPOINTS_ROOT / model_name
	best_marker = ckpt_dir / "last_best_checkpoint"
	if best_marker.is_file():
		ckpt_filename = best_marker.read_text(encoding="utf-8").strip().splitlines()[0]
		if ckpt_filename and (ckpt_dir / ckpt_filename).is_file():
			return ckpt_dir

	repo_id = f"alibabasglab/{model_name}"
	api_url = f"https://modelscope.cn/api/v1/models/{repo_id}/repo/files"
	resp = requests.get(api_url, proxies=MODELSCOPE_DIRECT_PROXIES, timeout=(15, 30))
	resp.raise_for_status()
	files = resp.json().get("Data", {}).get("Files", [])

	ckpt_dir.mkdir(parents=True, exist_ok=True)
	for file_info in files:
		file_name = str(file_info.get("Name") or "")
		if not file_name or file_name.startswith(".") or file_name in {"README.md", "configuration.json"}:
			continue
		expected_size = int(file_info.get("Size") or 0)
		download_url = f"https://modelscope.cn/models/{repo_id}/resolve/master/{file_name}"
		dest_file = ckpt_dir / file_name
		logger.info("Fetching %s/%s (%.1f MB) from ModelScope...", repo_id, file_name, expected_size / 1024 / 1024)
		_download_file_parallel(download_url, dest_file, expected_size=expected_size)

	return ckpt_dir


def _get_loaded_model() -> Any:
	"""Loads and caches the ClearVoice MossFormer2_SE_48K singleton under audio_denoise/checkpoints."""
	global _CLEARVOICE_INSTANCE, _LOADED_MODEL_NAME
	model_name = resolve_model_name()
	with _MODEL_LOCK:
		if _CLEARVOICE_INSTANCE is not None and _LOADED_MODEL_NAME == model_name:
			return _CLEARVOICE_INSTANCE

		_ensure_checkpoint_downloaded(model_name)
		logger.info("Loading ClearerVoice model: %s", model_name)
		start_ts = time.perf_counter()

		import torch
		from clearvoice import ClearVoice

		# PyTorch 2.6+ defaults weights_only=True; wrap torch.load during checkpoint load if needed by ClearVoice.
		orig_torch_load = torch.load

		def _compat_torch_load(*args: Any, **kwargs: Any) -> Any:
			kwargs.setdefault("weights_only", False)
			return orig_torch_load(*args, **kwargs)

		prev_cwd = Path.cwd()
		try:
			torch.load = _compat_torch_load  # type: ignore[assignment]
			os.chdir(MODULE_ROOT)
			_CLEARVOICE_INSTANCE = ClearVoice(task="speech_enhancement", model_names=[model_name])
			_LOADED_MODEL_NAME = model_name
		finally:
			torch.load = orig_torch_load  # type: ignore[assignment]
			os.chdir(prev_cwd)

		_configure_safe_device(_CLEARVOICE_INSTANCE)
		device = getattr(_CLEARVOICE_INSTANCE.models[0], "device", "unknown")
		logger.info("ClearerVoice %s ready in %.2fs (device=%s)", model_name, time.perf_counter() - start_ts, device)
		return _CLEARVOICE_INSTANCE


def _configure_safe_device(clearvoice_instance: Any) -> None:
	"""Verifies MPS kernel compatibility with current macOS Metal version and falls back to CPU if unsupported."""
	import torch

	for sub_model in getattr(clearvoice_instance, "models", []):
		current_device = getattr(sub_model, "device", None)
		if str(current_device) != "mps":
			continue
		try:
			probe = torch.ones((1, 2, 4), dtype=torch.float32, device="mps")
			torch.nn.functional.group_norm(probe, 1)
			torch.mps.synchronize()
		except Exception as exc:
			logger.warning("PyTorch MPS Metal shader incompatible with host OS (%s); falling back to CPU.", exc)
			cpu_device = torch.device("cpu")
			sub_model.device = cpu_device
			if getattr(sub_model, "args", None) is not None:
				sub_model.args.use_cuda = 0
			if getattr(sub_model, "model", None) is not None:
				sub_model.model.to(cpu_device)


def _convert_to_48k_mono_wav(raw_bytes: bytes, filename: str, dest_wav: Path) -> None:
	"""Converts any browser or local audio format into 48kHz mono PCM WAV required by MossFormer2_SE_48K."""
	if not raw_bytes:
		raise ValueError("Input audio is empty.")

	suffix = Path(filename or "input.webm").suffix.lower() or ".webm"
	with tempfile.TemporaryDirectory(prefix="denoise-in-") as tmp_dir:
		raw_path = Path(tmp_dir) / f"in{suffix}"
		raw_path.write_bytes(raw_bytes)
		subprocess.run(
			[
				"ffmpeg",
				"-y",
				"-i",
				str(raw_path),
				"-ac",
				"1",
				"-ar",
				str(TARGET_SAMPLE_RATE),
				"-c:a",
				"pcm_s16le",
				str(dest_wav),
			],
			stdout=subprocess.DEVNULL,
			stderr=subprocess.DEVNULL,
			check=True,
			timeout=30,
		)


def _extract_waveform(output: Any) -> np.ndarray:
	"""Extracts a 1D float32 numpy waveform from ClearVoice output tensor/array/dict."""
	data = output
	if isinstance(data, dict):
		data = next(iter(data.values()))
	if hasattr(data, "detach"):
		data = data.detach().cpu().numpy()
	arr = np.asarray(data, dtype=np.float32)
	if arr.ndim > 1:
		arr = arr[0]
	arr = arr.reshape(-1)
	peak = float(np.max(np.abs(arr))) if arr.size else 0.0
	if peak > 1.0:
		arr = arr / peak * 0.98
	return arr


def _blend_room_tone(clean: np.ndarray, original: np.ndarray, sample_rate: int) -> np.ndarray:
	"""Keeps a faint trace of the room, at the same low level however noisy the room was, so the voice is not hollow."""
	length = min(clean.shape[0], original.shape[0])
	removed = original[:length] - clean[:length]
	frame_len = int(sample_rate * ROOM_TONE_FRAME_SECONDS)
	if length < frame_len:
		return clean
	frames = removed[: length // frame_len * frame_len].reshape(-1, frame_len)
	# The loud end decides, otherwise passing cars or voices would still stand out.
	noise_level = float(np.percentile(np.sqrt(np.mean(frames**2, axis=1)), 90))
	ratio = min(ROOM_TONE_MAX_RATIO, ROOM_TONE_LEVEL / max(noise_level, 1e-7))
	return clean[:length] + ratio * removed


def _get_voice_detector() -> Any:
	"""Loads and caches the Silero voice activity model (MIT), which tells human speech from other sounds."""
	global _VOICE_DETECTOR
	if _VOICE_DETECTOR is None:
		from silero_vad import load_silero_vad

		_VOICE_DETECTOR = load_silero_vad(onnx=True)
	return _VOICE_DETECTOR


def _detect_speech_spans(wave: np.ndarray, sample_rate: int) -> list[tuple[int, int]]:
	"""Returns the (start, end) sample ranges that the voice activity model confidently recognizes as speech."""
	import torch
	from scipy.signal import resample_poly
	from silero_vad import get_speech_timestamps

	step = sample_rate // VOICE_SAMPLE_RATE
	audio = torch.from_numpy(resample_poly(wave, 1, step).astype(np.float32))
	with _MODEL_LOCK:
		detector = _get_voice_detector()
		spans = get_speech_timestamps(
			audio,
			detector,
			sampling_rate=VOICE_SAMPLE_RATE,
			threshold=VOICE_THRESHOLD,
			min_speech_duration_ms=VOICE_MIN_SPEECH_MS,
			min_silence_duration_ms=VOICE_MIN_PAUSE_MS,
			speech_pad_ms=0,
		)
		detector.reset_states()
		scores = [
			float(detector(audio[i : i + VOICE_FRAME_SAMPLES], VOICE_SAMPLE_RATE))
			for i in range(0, audio.shape[0] - VOICE_FRAME_SAMPLES + 1, VOICE_FRAME_SAMPLES)
		]

	# Hiss can look slightly like speech, so each part starts at its first frame with a high score.
	confident = []
	for span in spans:
		first, last = span["start"] // VOICE_FRAME_SAMPLES, span["end"] // VOICE_FRAME_SAMPLES
		sure = next((i for i in range(first, min(last + 1, len(scores))) if scores[i] >= VOICE_CONFIDENT_SCORE), None)
		if sure is not None:
			confident.append((max(span["start"], sure * VOICE_FRAME_SAMPLES) * step, span["end"] * step))
	return confident


def _soften_non_speech(wave: np.ndarray, sample_rate: int) -> np.ndarray:
	"""Lowers breaths, coughs and hiss to the recording's own background level, and shortens long silent ends."""
	spans = _detect_speech_spans(wave, sample_rate)
	frame_len = int(sample_rate * VOICE_LEVEL_FRAME_SECONDS)
	if not spans or wave.shape[0] < frame_len:
		return wave

	lead, tail = int(sample_rate * VOICE_LEAD_SECONDS), int(sample_rate * VOICE_TAIL_SECONDS)
	is_speech = np.zeros(wave.shape[0], dtype=bool)
	for start, end in spans:
		is_speech[max(0, start - lead) : end + tail] = True

	level = np.sqrt(np.convolve(wave**2, np.full(frame_len, 1.0 / frame_len, dtype=np.float32), mode="same").clip(min=0.0))
	# Taken from the pauses, so that the room sounds the same before, between and under the words.
	pauses = level[~is_speech]
	background = float(np.clip(np.percentile(pauses, 25), *VOICE_BACKGROUND_RANGE)) if pauses.size else 0.0
	# Never raise or fully mute anything: a dead silent hole in a pause sounds more unnatural than quiet room tone.
	gain = np.where(is_speech, 1.0, np.minimum(1.0, background / np.maximum(level, 1e-7))).astype(np.float32)
	fade_len = int(sample_rate * VOICE_FADE_SECONDS)
	padded_gain = np.pad(gain, (fade_len // 2, fade_len - fade_len // 2 - 1), mode="edge")
	gain = np.convolve(padded_gain, np.full(fade_len, 1.0 / fade_len, dtype=np.float32), mode="valid")

	edge = int(sample_rate * VOICE_EDGE_SECONDS)
	return (wave * gain)[max(0, spans[0][0] - edge) : spans[-1][1] + edge]


def get_health() -> HealthVo:
	"""Returns liveness and model load state of the standalone denoising service."""
	model_name = resolve_model_name()
	loaded = _CLEARVOICE_INSTANCE is not None and _LOADED_MODEL_NAME == model_name
	return HealthVo(status="ok", model=model_name, model_loaded=loaded)


def denoise_bytes(
	raw_bytes: bytes,
	filename: str = "recording.webm",
	output_path: str | Path | None = None,
) -> DenoiseVo:
	"""Runs heavy AI speech enhancement (MossFormer2_SE_48K) on audio bytes and saves a clean 48kHz WAV."""
	start_ts = time.perf_counter()
	model_name = resolve_model_name()
	cv = _get_loaded_model()

	if output_path is not None and str(output_path).strip():
		dest_wav = Path(output_path).expanduser().resolve()
		dest_wav.parent.mkdir(parents=True, exist_ok=True)
	else:
		timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
		dest_wav = resolve_output_dir() / f"denoised_{timestamp}.wav"

	with tempfile.TemporaryDirectory(prefix="denoise-run-") as tmp_dir:
		input_wav = Path(tmp_dir) / "input_48k.wav"
		_convert_to_48k_mono_wav(raw_bytes, filename, input_wav)

		audio_np, sr = sf.read(str(input_wav), dtype="float32")
		if audio_np.ndim > 1:
			audio_np = audio_np.mean(axis=1)
		if audio_np.size == 0:
			raise ValueError("Input audio contains zero samples.")

		batch_input = np.reshape(audio_np, [1, audio_np.shape[0]]).astype(np.float32)
		with _MODEL_LOCK:
			enhanced = cv(batch_input, online_write=False)

	clean_wave = _extract_waveform(enhanced)
	if clean_wave.size == 0:
		raise RuntimeError("ClearerVoice returned empty enhanced audio.")
	clean_wave = _blend_room_tone(clean_wave, audio_np, TARGET_SAMPLE_RATE)
	clean_wave = _soften_non_speech(clean_wave, TARGET_SAMPLE_RATE)

	sf.write(str(dest_wav), clean_wave, TARGET_SAMPLE_RATE, subtype="PCM_16")
	duration_seconds = round(float(clean_wave.shape[0]) / float(TARGET_SAMPLE_RATE), 3)
	elapsed_seconds = round(time.perf_counter() - start_ts, 3)
	logger.info("Denoised WAV saved: %s (duration=%.2fs, elapsed=%.2fs)", dest_wav, duration_seconds, elapsed_seconds)

	out_dir = resolve_output_dir().resolve()
	audio_url = f"/api/v1/denoise/files/{dest_wav.name}" if dest_wav.resolve().is_relative_to(out_dir) else ""
	return DenoiseVo(
		audio_path=str(dest_wav),
		audio_url=audio_url,
		sample_rate=TARGET_SAMPLE_RATE,
		duration_seconds=duration_seconds,
		elapsed_seconds=elapsed_seconds,
		model=model_name,
	)


def denoise_file(input_path: str | Path, output_path: str | Path | None = None) -> DenoiseVo:
	"""Runs heavy AI speech enhancement on a local audio file."""
	src = Path(input_path).expanduser().resolve()
	if not src.is_file():
		raise FileNotFoundError(f"Input audio file not found: {src}")
	return denoise_bytes(src.read_bytes(), filename=src.name, output_path=output_path)


def resolve_output_audio_file(filename: str) -> Path:
	"""Resolves a safe denoised WAV path strictly inside DENOISE_OUTPUT_DIR."""
	out_dir = resolve_output_dir()
	safe_name = Path(filename).name
	if not safe_name or safe_name != filename or Path(safe_name).suffix.lower() != ".wav":
		raise ValueError("Invalid audio filename.")
	target = (out_dir / safe_name).resolve()
	if not target.is_relative_to(out_dir.resolve()) or not target.is_file():
		raise FileNotFoundError(f"Denoised audio not found: {safe_name}")
	return target
