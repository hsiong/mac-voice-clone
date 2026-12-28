from __future__ import annotations

import concurrent.futures
import hashlib
import json
import logging
import math
import os
import re
import shutil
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

from qwen3_tts.config import settings
from qwen3_tts.model.req import RegisterVoiceReq, SynthesizeReq
from qwen3_tts.model.vo import AudioFileVo, HealthVo, SynthesizeVo, VoiceProfileVo

logger = logging.getLogger("qwen3_tts.core")

ENGINE_NAME = "qwen3_tts"
FEATURE_FILENAME = "qwen3_tts.safetensors"
DEFAULT_MODEL_ID = "mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8011
DEFAULT_LANG = "auto"
SPEED_NOOP_EPSILON = 1e-4
MODULE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = MODULE_ROOT.parent
DEFAULT_OUTPUT_DIR = REPO_ROOT / "output" / "audio" / "qwen3_tts"
DEFAULT_VOICES_DIR = REPO_ROOT / "output" / "audio" / "voices"
DEFAULT_MODELS_DIR = MODULE_ROOT / "models"
MODELSCOPE_DIRECT_PROXIES = {"http": None, "https": None}
VOICE_ID_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")

_MODEL_LOCK = threading.Lock()
_MODEL_INSTANCE: Any | None = None
_LOADED_MODEL_ID: str | None = None


def log_effective_config() -> None:
	"""Logs configurable environment keys and recommended values on startup."""
	logger.info("QWEN3_TTS_MODEL=%s", resolve_model_id())
	logger.info("QWEN3_TTS_HOST=%s", resolve_host())
	logger.info("QWEN3_TTS_PORT=%s", resolve_port())
	logger.info("QWEN3_TTS_VOICES_DIR=%s", resolve_voices_dir())
	logger.info("QWEN3_TTS_OUTPUT_DIR=%s", resolve_output_dir())
	logger.info("QWEN3_TTS_DEFAULT_VOICE_ID=%s", resolve_default_voice_id() or "<voice_id>")
	logger.info("QWEN3_TTS_LANG=%s", resolve_lang_code())


def resolve_model_id() -> str:
	"""Returns the configured Qwen3-TTS MLX Base model identifier."""
	configured = (settings.QWEN3_TTS_MODEL or os.environ.get("QWEN3_TTS_MODEL") or "").strip()
	return configured or DEFAULT_MODEL_ID


def resolve_host() -> str:
	"""Returns the configured HTTP server bind host."""
	configured = (settings.QWEN3_TTS_HOST or os.environ.get("QWEN3_TTS_HOST") or "").strip()
	return configured or DEFAULT_HOST


def resolve_port() -> int:
	"""Returns the configured HTTP server port."""
	raw_port = (settings.QWEN3_TTS_PORT or os.environ.get("QWEN3_TTS_PORT") or "").strip()
	return int(raw_port) if raw_port else DEFAULT_PORT


def resolve_output_dir() -> Path:
	"""Returns and ensures the output directory for synthesized WAV files."""
	raw_dir = (settings.QWEN3_TTS_OUTPUT_DIR or os.environ.get("QWEN3_TTS_OUTPUT_DIR") or "").strip()
	out_dir = Path(raw_dir).expanduser().resolve() if raw_dir else DEFAULT_OUTPUT_DIR
	out_dir.mkdir(parents=True, exist_ok=True)
	return out_dir


def resolve_voices_dir() -> Path:
	"""Returns and ensures the shared voice profile directory."""
	raw_dir = (settings.QWEN3_TTS_VOICES_DIR or os.environ.get("QWEN3_TTS_VOICES_DIR") or "").strip()
	voices_dir = Path(raw_dir).expanduser().resolve() if raw_dir else DEFAULT_VOICES_DIR
	voices_dir.mkdir(parents=True, exist_ok=True)
	return voices_dir


def resolve_default_voice_id() -> str:
	"""Returns the optional default voice_id configured via environment."""
	return (settings.QWEN3_TTS_DEFAULT_VOICE_ID or os.environ.get("QWEN3_TTS_DEFAULT_VOICE_ID") or "").strip()


def resolve_lang_code() -> str:
	"""Returns the configured default language code."""
	configured = (settings.QWEN3_TTS_LANG or os.environ.get("QWEN3_TTS_LANG") or "").strip()
	return configured or DEFAULT_LANG


def _derive_voice_id(raw_name: str) -> str:
	"""Converts any user-facing voice name (including Chinese) into a safe deterministic folder ID."""
	clean = (raw_name or "").strip()
	if not clean:
		raise ValueError("音色名不能为空。")
	if VOICE_ID_PATTERN.match(clean):
		return clean
	digest = hashlib.sha1(clean.encode("utf-8")).hexdigest()[:10]
	return f"voice_{digest}"


def _validate_voice_id(voice_id: str) -> str:
	"""Validates a voice_id to guarantee safe directory naming without path traversal."""
	clean = (voice_id or "").strip()
	if not VOICE_ID_PATTERN.match(clean):
		raise ValueError("无效的音色标识。")
	return clean


def _download_file_parallel(url: str, dest: Path, expected_size: int, workers: int = 8) -> None:
	"""Downloads a model file via parallel HTTP Range requests directly from ModelScope CDN."""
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
					if now - last_log_ts >= 5.0 or completed_bytes >= expected_size:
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


def _list_modelscope_files_recursive(repo_id: str, root: str = "") -> list[tuple[str, int]]:
	"""Recursively enumerates downloadable files (relative path, size) in a ModelScope repository."""
	url = f"https://modelscope.cn/api/v1/models/{repo_id}/repo/files"
	if root:
		url = f"{url}?Root={root}"
	resp = requests.get(url, proxies=MODELSCOPE_DIRECT_PROXIES, timeout=(15, 30))
	resp.raise_for_status()
	entries = resp.json().get("Data", {}).get("Files", []) or []

	collected: list[tuple[str, int]] = []
	for item in entries:
		rel_path = str(item.get("Path") or item.get("Name") or "")
		item_type = str(item.get("Type") or "")
		if not rel_path or Path(rel_path).name.startswith("."):
			continue
		if item_type == "tree":
			collected.extend(_list_modelscope_files_recursive(repo_id, rel_path))
		else:
			collected.append((rel_path, int(item.get("Size") or 0)))
	return collected


def _ensure_modelscope_repo(repo_id: str) -> Path:
	"""Ensures all Qwen3-TTS weights including speech_tokenizer/ are downloaded under qwen3_tts/models/."""
	repo_name = repo_id.split("/")[-1]
	target_dir = DEFAULT_MODELS_DIR / repo_name
	target_dir.mkdir(parents=True, exist_ok=True)

	# Skip remote listing once main weights and speech tokenizer weights are already present locally.
	if (
		(target_dir / "model.safetensors").is_file()
		and (target_dir / "config.json").is_file()
		and (target_dir / "speech_tokenizer" / "model.safetensors").is_file()
	):
		return target_dir

	needed_exts = {".json", ".safetensors", ".txt", ".model"}
	all_files = _list_modelscope_files_recursive(repo_id)
	for rel_path, expected_size in all_files:
		if Path(rel_path).suffix.lower() not in needed_exts:
			continue
		dest_file = target_dir / rel_path
		if dest_file.exists() and expected_size > 0 and dest_file.stat().st_size == expected_size:
			continue
		download_url = f"https://modelscope.cn/models/{repo_id}/resolve/master/{rel_path}"
		logger.info("Fetching %s/%s (%.1f MB) from ModelScope...", repo_id, rel_path, expected_size / 1024 / 1024)
		_download_file_parallel(download_url, dest_file, expected_size=expected_size)

	return target_dir


def _get_loaded_model() -> Any:
	"""Loads and caches the Qwen3-TTS Base MLX model singleton in thread-safe manner."""
	global _MODEL_INSTANCE, _LOADED_MODEL_ID
	target_model_id = resolve_model_id()
	with _MODEL_LOCK:
		if _MODEL_INSTANCE is not None and _LOADED_MODEL_ID == target_model_id:
			return _MODEL_INSTANCE

		os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
		os.environ.setdefault("HF_HUB_ENABLE_HF_TRANSFER", "0")

		model_source: str | Path = target_model_id
		candidate_local = Path(target_model_id).expanduser()
		if candidate_local.exists():
			model_source = candidate_local.resolve()
		elif target_model_id.startswith(("mlx-community/", "Qwen/")):
			model_source = _ensure_modelscope_repo(target_model_id)

		logger.info("Loading local Qwen3-TTS MLX model from: %s", model_source)
		start_ts = time.perf_counter()
		from mlx_audio.tts.utils import load_model

		_MODEL_INSTANCE = load_model(model_source)
		_LOADED_MODEL_ID = target_model_id
		logger.info(
			"Qwen3-TTS model ready in %.2fs (sample_rate=%s)",
			time.perf_counter() - start_ts,
			getattr(_MODEL_INSTANCE, "sample_rate", 24000),
		)
		return _MODEL_INSTANCE


def _normalize_audio_to_wav(source_bytes: bytes, source_filename: str, dest_wav: Path, sample_rate: int = 24000) -> float:
	"""Converts any uploaded or local audio clip to clean 24kHz mono 16-bit PCM WAV and returns its duration."""
	if not source_bytes:
		raise ValueError("参考音频为空。")

	dest_wav.parent.mkdir(parents=True, exist_ok=True)
	suffix = Path(source_filename or "recording.webm").suffix.lower() or ".webm"

	with tempfile.TemporaryDirectory(prefix="qwen3-tts-norm-") as tmp_dir:
		raw_path = Path(tmp_dir) / f"raw{suffix}"
		raw_path.write_bytes(source_bytes)
		subprocess.run(
			[
				"ffmpeg",
				"-y",
				"-i",
				str(raw_path),
				"-ac",
				"1",
				"-ar",
				str(sample_rate),
				"-c:a",
				"pcm_s16le",
				str(dest_wav),
			],
			stdout=subprocess.DEVNULL,
			stderr=subprocess.DEVNULL,
			check=True,
			timeout=30,
		)

	info = sf.info(str(dest_wav))
	return round(float(info.duration), 3)


def _build_atempo_filter(speed: float) -> str:
	"""Builds a chained ffmpeg atempo filter string covering speed values outside [0.5, 2.0]."""
	if isinstance(speed, bool) or not math.isfinite(speed) or speed <= 0.0:
		raise ValueError(f"Invalid speed multiplier: {speed}")
	factors: list[float] = []
	remaining = float(speed)
	while remaining < 0.5:
		factors.append(0.5)
		remaining /= 0.5
	while remaining > 2.0:
		factors.append(2.0)
		remaining /= 2.0
	factors.append(remaining)
	return ",".join(f"atempo={factor:.6g}" for factor in factors)


def _apply_speed_change(source_wav: Path, dest_wav: Path, speed: float, sample_rate: int = 24000) -> float:
	"""Applies pitch-preserving tempo adjustment via ffmpeg atempo and returns output duration in seconds."""
	source_path = Path(source_wav).resolve()
	dest_path = Path(dest_wav).resolve()
	if not source_path.is_file():
		raise FileNotFoundError(f"Source WAV not found: {source_path}")

	dest_path.parent.mkdir(parents=True, exist_ok=True)
	if abs(speed - 1.0) <= SPEED_NOOP_EPSILON:
		if source_path != dest_path:
			with tempfile.TemporaryDirectory(dir=dest_path.parent, prefix=".qwen3-tts-speed-") as tmp_dir:
				tmp_out = Path(tmp_dir) / "out.wav"
				shutil.copy2(source_path, tmp_out)
				tmp_out.replace(dest_path)
		return round(float(sf.info(str(dest_path)).duration), 3)

	atempo_filter = _build_atempo_filter(speed)
	with tempfile.TemporaryDirectory(dir=dest_path.parent, prefix=".qwen3-tts-speed-") as tmp_dir:
		tmp_out = Path(tmp_dir) / "out.wav"
		subprocess.run(
			[
				"ffmpeg",
				"-y",
				"-i",
				str(source_path),
				"-filter:a",
				atempo_filter,
				"-ac",
				"1",
				"-ar",
				str(sample_rate),
				"-c:a",
				"pcm_s16le",
				str(tmp_out),
			],
			stdout=subprocess.DEVNULL,
			stderr=subprocess.PIPE,
			check=True,
			timeout=60,
		)
		tmp_out.replace(dest_path)

	info = sf.info(str(dest_path))
	return round(float(info.duration), 3)


def _load_wav_as_mx_array(wav_path: Path, sample_rate: int = 24000) -> Any:
	"""Loads a 24kHz mono WAV file directly as float32 MLX array."""
	import mlx.core as mx
	from scipy.signal import resample

	samples, orig_sr = sf.read(str(wav_path), dtype="float32")
	if samples.ndim > 1:
		samples = samples.mean(axis=1)
	if orig_sr != sample_rate:
		target_len = int(round(len(samples) * sample_rate / orig_sr))
		samples = resample(samples, target_len).astype(np.float32)
	return mx.array(samples, dtype=mx.float32)


def _extract_and_save_qwen3_features(ref_wav: Path, ref_text: str, feature_path: Path) -> None:
	"""Extracts Qwen3-TTS speech_tokenizer ref_codes, ref_text_ids, and speaker_embedding into safetensors."""
	import mlx.core as mx

	model = _get_loaded_model()
	sample_rate = int(getattr(model, "sample_rate", 24000))
	ref_audio_mx = _load_wav_as_mx_array(ref_wav, sample_rate=sample_rate)

	with _MODEL_LOCK:
		audio_3d = ref_audio_mx[None, None, :] if ref_audio_mx.ndim == 1 else ref_audio_mx[None, :]
		ref_codes = model.speech_tokenizer.encode(audio_3d)
		speaker_embedding = model.extract_speaker_embedding(ref_audio_mx, sr=sample_rate)

		clean_ref_text = (ref_text or "").strip()
		if clean_ref_text:
			ref_chat = f"<|im_start|>assistant\n{clean_ref_text}<|im_end|>\n"
			ref_ids = mx.array(model.tokenizer.encode(ref_chat), dtype=mx.int32)[None, :]
			ref_text_ids = ref_ids[:, 3:-2]
		else:
			ref_text_ids = mx.zeros((1, 0), dtype=mx.int32)

		mx.eval(ref_codes, speaker_embedding, ref_text_ids)

		# Also warm the in-memory ICL cache immediately for subsequent synthesis calls.
		if clean_ref_text:
			cache_key = (clean_ref_text, (ref_audio_mx.size, float(ref_audio_mx.sum())))
			model._icl_cache[cache_key] = (ref_codes, ref_text_ids)

	feature_path.parent.mkdir(parents=True, exist_ok=True)
	mx.save_safetensors(
		str(feature_path),
		{
			"ref_codes": ref_codes,
			"ref_text_ids": ref_text_ids,
			"speaker_embedding": speaker_embedding,
		},
	)
	logger.info("Persisted Qwen3-TTS speaker features: %s", feature_path)


def _read_voice_profile(voice_dir: Path) -> VoiceProfileVo | None:
	"""Loads a VoiceProfileVo from a persisted voice profile directory."""
	meta_path = voice_dir / "meta.json"
	ref_wav = voice_dir / "ref.wav"
	feature_path = voice_dir / FEATURE_FILENAME
	if not meta_path.is_file() or not ref_wav.is_file():
		return None
	try:
		meta = json.loads(meta_path.read_text(encoding="utf-8"))
	except Exception:
		return None

	voice_id = str(meta.get("voice_id") or voice_dir.name)
	return VoiceProfileVo(
		voice_id=voice_id,
		display_name=str(meta.get("display_name") or voice_id),
		engine=ENGINE_NAME if feature_path.is_file() else str(meta.get("engine") or "shared"),
		ref_text=str(meta.get("ref_text") or ""),
		ref_audio_path=str(ref_wav.resolve()),
		ref_audio_url=f"/api/v1/voices/{voice_id}/ref.wav",
		feature_path=str(feature_path.resolve()) if feature_path.is_file() else "",
		ref_duration_seconds=float(meta.get("ref_duration_seconds") or 0.0),
		updated_at=str(meta.get("updated_at") or ""),
	)


def register_voice_from_bytes(
	voice_id: str,
	ref_filename: str,
	ref_bytes: bytes,
	ref_text: str = "",
	display_name: str | None = None,
) -> VoiceProfileVo:
	"""Normalizes reference audio, extracts Qwen3-TTS speaker features, and persists the voice profile."""
	raw_label = (display_name or "").strip() or (voice_id or "").strip()
	clean_voice_id = _derive_voice_id(voice_id or raw_label)
	voice_dir = resolve_voices_dir() / clean_voice_id
	voice_dir.mkdir(parents=True, exist_ok=True)

	ref_wav = voice_dir / "ref.wav"
	feature_path = voice_dir / FEATURE_FILENAME
	ref_duration = _normalize_audio_to_wav(ref_bytes, ref_filename, ref_wav, sample_rate=24000)

	_extract_and_save_qwen3_features(ref_wav, ref_text, feature_path)

	now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
	meta = {
		"voice_id": clean_voice_id,
		"display_name": raw_label or clean_voice_id,
		"engine": ENGINE_NAME,
		"model_id": resolve_model_id(),
		"ref_text": (ref_text or "").strip(),
		"ref_duration_seconds": ref_duration,
		"sample_rate": 24000,
		"updated_at": now_str,
	}
	(voice_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

	profile = _read_voice_profile(voice_dir)
	if profile is None:
		raise RuntimeError(f"Failed to read persisted voice profile: {clean_voice_id}")
	logger.info("Registered Qwen3-TTS voice profile '%s' (ref_duration=%.2fs)", clean_voice_id, ref_duration)
	return profile


def register_voice(req: RegisterVoiceReq) -> VoiceProfileVo:
	"""Registers a persisted voice profile from a local reference audio file path."""
	src_path = Path(req.ref_audio).expanduser().resolve()
	if not src_path.is_file():
		raise FileNotFoundError(f"Reference audio file not found: {src_path}")
	return register_voice_from_bytes(
		voice_id=req.voice_id,
		ref_filename=src_path.name,
		ref_bytes=src_path.read_bytes(),
		ref_text=req.ref_text,
		display_name=req.display_name,
	)


def list_voices() -> list[VoiceProfileVo]:
	"""Lists all persisted voice profiles under QWEN3_TTS_VOICES_DIR sorted newest first."""
	voices_dir = resolve_voices_dir()
	profiles: list[VoiceProfileVo] = []
	for child in voices_dir.iterdir():
		if not child.is_dir():
			continue
		profile = _read_voice_profile(child)
		if profile is not None:
			profiles.append(profile)
	profiles.sort(key=lambda item: item.updated_at, reverse=True)
	return profiles


def delete_voice(voice_id: str) -> bool:
	"""Deletes a persisted voice profile directory."""
	clean_id = _validate_voice_id(voice_id)
	voice_dir = (resolve_voices_dir() / clean_id).resolve()
	if not voice_dir.is_relative_to(resolve_voices_dir().resolve()) or not voice_dir.exists():
		raise FileNotFoundError(f"Voice profile not found: {clean_id}")
	shutil.rmtree(voice_dir)
	logger.info("Deleted voice profile: %s", clean_id)
	return True


def resolve_voice_ref_audio(voice_id: str) -> Path:
	"""Resolves the saved ref.wav path for a registered voice profile."""
	clean_id = _validate_voice_id(voice_id)
	ref_wav = (resolve_voices_dir() / clean_id / "ref.wav").resolve()
	if not ref_wav.is_relative_to(resolve_voices_dir().resolve()) or not ref_wav.is_file():
		raise FileNotFoundError(f"Reference WAV not found for voice_id: {clean_id}")
	return ref_wav


def _build_output_path(output_name: str | None, explicit_output_path: str | None) -> Path:
	"""Resolves either an explicit destination WAV path or a generated name inside QWEN3_TTS_OUTPUT_DIR."""
	if explicit_output_path and explicit_output_path.strip():
		target = Path(explicit_output_path.strip()).expanduser().resolve()
		target.parent.mkdir(parents=True, exist_ok=True)
		return target

	out_dir = resolve_output_dir()
	if output_name:
		safe_stem = "".join(ch for ch in output_name.strip() if ch.isalnum() or ch in {"-", "_"})
		if safe_stem:
			return out_dir / f"{safe_stem}.wav"
	timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
	return out_dir / f"qwen3_tts_{timestamp}.wav"


def get_health() -> HealthVo:
	"""Returns current standalone Qwen3-TTS service health, model state, and registered voice count."""
	model_id = resolve_model_id()
	is_loaded = _MODEL_INSTANCE is not None and _LOADED_MODEL_ID == model_id
	return HealthVo(
		status="ok",
		engine=ENGINE_NAME,
		model_id=model_id,
		model_loaded=is_loaded,
		voice_count=len(list_voices()),
	)


def _is_feature_current(feature_path: Path, ref_wav: Path) -> bool:
	"""Checks that features exist and are not older than the shared reference audio, which any engine may re-record."""
	return feature_path.is_file() and feature_path.stat().st_mtime_ns >= ref_wav.stat().st_mtime_ns


def _hydrate_icl_cache(model: Any, ref_audio_mx: Any, ref_text: str, feature_path: Path) -> None:
	"""Loads pre-extracted ref_codes and ref_text_ids from safetensors into Qwen3-TTS's ICL cache."""
	import mlx.core as mx

	if not ref_text or not feature_path.is_file():
		return
	cache_key = (ref_text, (ref_audio_mx.size, float(ref_audio_mx.sum())))
	if cache_key in model._icl_cache:
		return
	tensors = mx.load(str(feature_path))
	ref_codes = tensors.get("ref_codes")
	ref_text_ids = tensors.get("ref_text_ids")
	if ref_codes is not None and ref_text_ids is not None and int(ref_text_ids.shape[1]) > 0:
		model._icl_cache[cache_key] = (ref_codes, ref_text_ids)


def synthesize_speech(req: SynthesizeReq) -> SynthesizeVo:
	"""Synthesizes speech with Qwen3-TTS Base using a persisted voice_id (preferred) or ad-hoc ref_audio."""
	start_ts = time.perf_counter()
	target_voice_id = (req.voice_id or resolve_default_voice_id() or "").strip()
	lang_code = (req.lang_code or resolve_lang_code() or DEFAULT_LANG).strip()

	model = _get_loaded_model()
	model_id = resolve_model_id()
	sample_rate = int(getattr(model, "sample_rate", 24000))

	feature_path: Path | None = None
	if target_voice_id:
		clean_id = _validate_voice_id(target_voice_id)
		voice_dir = resolve_voices_dir() / clean_id
		profile = _read_voice_profile(voice_dir)
		if profile is None:
			raise FileNotFoundError(f"Voice profile not found: {clean_id}")
		ref_wav = voice_dir / "ref.wav"
		ref_text = (req.ref_text if req.ref_text is not None else profile.ref_text).strip()
		feature_path = voice_dir / FEATURE_FILENAME
		if not _is_feature_current(feature_path, ref_wav):
			# Extract Qwen3-TTS features when another engine created or re-recorded this shared voice.
			logger.info("Building Qwen3-TTS features lazily for shared voice profile '%s'...", clean_id)
			_extract_and_save_qwen3_features(ref_wav, ref_text, feature_path)
		ref_audio_mx = _load_wav_as_mx_array(ref_wav, sample_rate=sample_rate)
		used_voice_id = clean_id
	else:
		if not req.ref_audio or not req.ref_audio.strip():
			raise ValueError("请提供 voice_id 或 ref_audio。")
		src_audio = Path(req.ref_audio).expanduser().resolve()
		if not src_audio.is_file():
			raise FileNotFoundError(f"Reference audio file not found: {src_audio}")
		with tempfile.TemporaryDirectory(prefix="qwen3-adhoc-") as tmp_dir:
			norm_wav = Path(tmp_dir) / "ref.wav"
			_normalize_audio_to_wav(src_audio.read_bytes(), src_audio.name, norm_wav, sample_rate=sample_rate)
			ref_audio_mx = _load_wav_as_mx_array(norm_wav, sample_rate=sample_rate)
		ref_text = (req.ref_text or "").strip()
		used_voice_id = "ad-hoc"

	logger.info("Synthesizing with Qwen3-TTS via voice_id='%s' (chars=%d, lang=%s, speed=%.2f)", used_voice_id, len(req.text), lang_code, req.speed)
	audio_chunks: list[np.ndarray] = []
	with _MODEL_LOCK:
		if feature_path is not None:
			_hydrate_icl_cache(model, ref_audio_mx, ref_text, feature_path)
		for result in model.generate(
			text=req.text.strip(),
			ref_audio=ref_audio_mx,
			ref_text=ref_text or None,
			lang_code=lang_code,
			verbose=False,
		):
			chunk_np = np.asarray(result.audio, dtype=np.float32).reshape(-1)
			if chunk_np.size > 0:
				audio_chunks.append(chunk_np)
			if getattr(result, "sample_rate", None):
				sample_rate = int(result.sample_rate)

	if not audio_chunks:
		raise RuntimeError("Qwen3-TTS returned empty audio output.")

	waveform = np.concatenate(audio_chunks, axis=0)
	output_path = _build_output_path(req.output_name, req.output_path)
	if abs(req.speed - 1.0) > SPEED_NOOP_EPSILON:
		with tempfile.TemporaryDirectory(prefix="qwen3-tts-speed-") as tmp_dir:
			raw_wav = Path(tmp_dir) / "raw.wav"
			sf.write(str(raw_wav), waveform, sample_rate, subtype="PCM_16")
			duration_seconds = _apply_speed_change(raw_wav, output_path, req.speed, sample_rate=sample_rate)
	else:
		sf.write(str(output_path), waveform, sample_rate, subtype="PCM_16")
		duration_seconds = round(float(waveform.shape[0]) / float(sample_rate), 3)
	elapsed_seconds = round(time.perf_counter() - start_ts, 3)
	logger.info("Synthesized Qwen3-TTS WAV saved: %s (voice_id=%s, duration=%.2fs, elapsed=%.2fs)", output_path, used_voice_id, duration_seconds, elapsed_seconds)

	out_dir = resolve_output_dir().resolve()
	audio_url = f"/api/v1/tts/files/{output_path.name}" if output_path.resolve().is_relative_to(out_dir) else ""
	return SynthesizeVo(
		voice_id=used_voice_id,
		audio_path=str(output_path),
		audio_url=audio_url,
		sample_rate=sample_rate,
		duration_seconds=duration_seconds,
		elapsed_seconds=elapsed_seconds,
		model_id=model_id,
	)


def resolve_output_audio_file(filename: str) -> Path:
	"""Resolves a safe WAV file path strictly inside QWEN3_TTS_OUTPUT_DIR."""
	out_dir = resolve_output_dir()
	safe_name = Path(filename).name
	if not safe_name or safe_name != filename or Path(safe_name).suffix.lower() != ".wav":
		raise ValueError("Invalid audio filename.")
	target = (out_dir / safe_name).resolve()
	if not target.is_relative_to(out_dir.resolve()) or not target.is_file():
		raise FileNotFoundError(f"Audio file not found: {safe_name}")
	return target


def list_output_audio_files() -> list[AudioFileVo]:
	"""Lists generated WAV files in output/audio/qwen3_tts sorted newest first."""
	out_dir = resolve_output_dir()
	wav_files = sorted(
		(p for p in out_dir.glob("*.wav") if p.is_file()),
		key=lambda item: item.stat().st_mtime,
		reverse=True,
	)
	items: list[AudioFileVo] = []
	for wav_path in wav_files:
		stat = wav_path.stat()
		items.append(
			AudioFileVo(
				name=wav_path.name,
				url=f"/api/v1/tts/files/{wav_path.name}",
				size_kb=round(stat.st_size / 1024.0, 1),
				updated_at=datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
			)
		)
	return items
