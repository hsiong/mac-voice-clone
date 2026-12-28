from __future__ import annotations

import concurrent.futures
import hashlib
import json
import logging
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

from cosyvoice.config import settings
from cosyvoice.model.req import RegisterVoiceReq, SynthesizeReq
from cosyvoice.model.vo import AudioFileVo, HealthVo, SynthesizeVo, VoiceProfileVo

logger = logging.getLogger("cosyvoice.tts")

ENGINE_NAME = "cosyvoice3"
FEATURE_FILENAME = "cosyvoice3.safetensors"
DEFAULT_MODEL_ID = "mlx-community/Fun-CosyVoice3-0.5B-2512-8bit"
DEFAULT_S3_TOKENIZER_ID = "mlx-community/S3TokenizerV3"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8010
SPEED_NOOP_EPSILON = 1e-4
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT_DIR = REPO_ROOT / "output" / "audio" / "cosyvoice"
DEFAULT_VOICES_DIR = REPO_ROOT / "output" / "audio" / "voices"
DEFAULT_MODELS_DIR = REPO_ROOT / "cosyvoice" / "models"
MODELSCOPE_DIRECT_PROXIES = {"http": None, "https": None}
VOICE_ID_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")

_MODEL_LOCK = threading.Lock()
_MODEL_INSTANCE: Any | None = None
_LOADED_MODEL_ID: str | None = None


def log_effective_config() -> None:
	"""Logs configurable environment keys and recommended values on startup."""
	logger.info("COSYVOICE_MODEL=%s", resolve_model_id())
	logger.info("COSYVOICE_HOST=%s", resolve_host())
	logger.info("COSYVOICE_PORT=%s", resolve_port())
	logger.info("COSYVOICE_VOICES_DIR=%s", resolve_voices_dir())
	logger.info("COSYVOICE_OUTPUT_DIR=%s", resolve_output_dir())
	logger.info("COSYVOICE_DEFAULT_VOICE_ID=%s", resolve_default_voice_id() or "<voice_id>")
	logger.info("HF_HOME=%s", settings.HF_HOME or str(Path.home() / ".cache" / "huggingface"))


def resolve_model_id() -> str:
	"""Returns the configured CosyVoice MLX model identifier."""
	configured = (settings.COSYVOICE_MODEL or os.environ.get("COSYVOICE_MODEL") or "").strip()
	return configured or DEFAULT_MODEL_ID


def resolve_host() -> str:
	"""Returns the configured HTTP server bind host."""
	configured = (settings.COSYVOICE_HOST or os.environ.get("COSYVOICE_HOST") or "").strip()
	return configured or DEFAULT_HOST


def resolve_port() -> int:
	"""Returns the configured HTTP server port."""
	raw_port = (settings.COSYVOICE_PORT or os.environ.get("COSYVOICE_PORT") or "").strip()
	return int(raw_port) if raw_port else DEFAULT_PORT


def resolve_output_dir() -> Path:
	"""Returns and ensures the directory for synthesized WAV files."""
	raw_dir = (settings.COSYVOICE_OUTPUT_DIR or os.environ.get("COSYVOICE_OUTPUT_DIR") or "").strip()
	out_dir = Path(raw_dir).expanduser().resolve() if raw_dir else DEFAULT_OUTPUT_DIR
	out_dir.mkdir(parents=True, exist_ok=True)
	return out_dir


def resolve_voices_dir() -> Path:
	"""Returns and ensures the directory for persisted speaker voice profiles."""
	raw_dir = (settings.COSYVOICE_VOICES_DIR or os.environ.get("COSYVOICE_VOICES_DIR") or "").strip()
	voices_dir = Path(raw_dir).expanduser().resolve() if raw_dir else DEFAULT_VOICES_DIR
	voices_dir.mkdir(parents=True, exist_ok=True)
	return voices_dir


def resolve_default_voice_id() -> str:
	"""Returns the optional default voice_id configured via environment."""
	return (settings.COSYVOICE_DEFAULT_VOICE_ID or os.environ.get("COSYVOICE_DEFAULT_VOICE_ID") or "").strip()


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
	"""Downloads a file via parallel HTTP Range requests with per-chunk retry and timeout."""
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


def _ensure_modelscope_repo(repo_id: str) -> Path:
	"""Ensures a ModelScope mirror of an MLX repo is downloaded cleanly under cosyvoice/models/."""
	repo_name = repo_id.split("/")[-1]
	target_dir = DEFAULT_MODELS_DIR / repo_name
	target_dir.mkdir(parents=True, exist_ok=True)

	# Skip network calls completely once core weights and config are already present locally.
	if (target_dir / "model.safetensors").is_file() and (target_dir / "config.json").is_file():
		return target_dir

	api_url = f"https://modelscope.cn/api/v1/models/{repo_id}/repo/files"
	resp = requests.get(api_url, proxies=MODELSCOPE_DIRECT_PROXIES, timeout=(15, 30))
	resp.raise_for_status()
	files = resp.json().get("Data", {}).get("Files", [])
	needed_exts = {".json", ".safetensors", ".txt", ".model"}

	for file_info in files:
		file_name = str(file_info.get("Name") or "")
		if not file_name or file_name.startswith(".") or Path(file_name).suffix.lower() not in needed_exts:
			continue
		expected_size = int(file_info.get("Size") or 0)
		download_url = f"https://modelscope.cn/models/{repo_id}/resolve/master/{file_name}"
		dest_file = target_dir / file_name
		if dest_file.exists() and expected_size > 0 and dest_file.stat().st_size == expected_size:
			continue
		logger.info("Fetching %s/%s (%.1f MB) from ModelScope...", repo_id, file_name, expected_size / 1024 / 1024)
		_download_file_parallel(download_url, dest_file, expected_size=expected_size)

	return target_dir


def _load_local_s3_tokenizer(model: Any) -> None:
	"""Preloads S3TokenizerV3 from local cosyvoice/models/ for voice feature extraction."""
	if getattr(model, "_s3_tokenizer", None) is not None:
		return
	if not hasattr(model, "_s3_tokenizer"):
		return
	import mlx.core as mx
	from mlx_audio.codec.models.s3tokenizer import S3TokenizerV3

	s3_dir = _ensure_modelscope_repo(DEFAULT_S3_TOKENIZER_ID)
	weights_path = s3_dir / "model.safetensors"
	tokenizer = S3TokenizerV3("speech_tokenizer_v3")
	weights = mx.load(weights_path.as_posix(), format="safetensors")
	tokenizer.load_weights(list(weights.items()))
	mx.eval(tokenizer.parameters())
	model._s3_tokenizer = tokenizer


def _ensure_text_tokenizer_loaded(model: Any) -> None:
	"""Loads only the Qwen2 text tokenizer so synthesis with persisted voice features skips S3Tokenizer."""
	if getattr(model, "_tokenizer", None) is not None:
		return
	from transformers import AutoTokenizer

	model_path = Path(model.config.model_path)
	tokenizer_path = model_path / "tokenizer"
	if not tokenizer_path.exists():
		tokenizer_path = model_path / "qwen2"
	if not tokenizer_path.exists():
		tokenizer_path = model_path

	tokenizer = AutoTokenizer.from_pretrained(str(tokenizer_path))
	tokenizer.add_special_tokens(
		{
			"additional_special_tokens": [
				"<|endofprompt|>",
				"[breath]",
				"<strong>",
				"</strong>",
				"[noise]",
				"[laughter]",
				"[cough]",
				"[clucking]",
				"[accent]",
				"[quick_breath]",
				"<laughter>",
				"</laughter>",
				"[hissing]",
				"[sigh]",
				"[vocalized-noise]",
				"[lipsmack]",
				"[mn]",
			]
		}
	)
	model._tokenizer = tokenizer


def _get_loaded_model(require_feature_encoders: bool = False) -> Any:
	"""Loads and caches the CosyVoice MLX model singleton in thread-safe manner."""
	global _MODEL_INSTANCE, _LOADED_MODEL_ID
	target_model_id = resolve_model_id()
	with _MODEL_LOCK:
		if _MODEL_INSTANCE is None or _LOADED_MODEL_ID != target_model_id:
			os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
			os.environ.setdefault("HF_HUB_ENABLE_HF_TRANSFER", "0")

			custom_hf_home = (settings.HF_HOME or os.environ.get("HF_HOME") or "").strip()
			if custom_hf_home:
				os.environ["HF_HOME"] = str(Path(custom_hf_home).expanduser().resolve())

			model_source: str | Path = target_model_id
			candidate_local = Path(target_model_id).expanduser()
			if candidate_local.exists():
				model_source = candidate_local.resolve()
			elif target_model_id.startswith("mlx-community/"):
				model_source = _ensure_modelscope_repo(target_model_id)

			logger.info("Loading local MLX TTS model from: %s", model_source)
			start_ts = time.perf_counter()
			from mlx_audio.tts.utils import load_model

			_MODEL_INSTANCE = load_model(model_source)
			_LOADED_MODEL_ID = target_model_id
			logger.info(
				"Model wrapper ready in %.2fs (sample_rate=%s)",
				time.perf_counter() - start_ts,
				getattr(_MODEL_INSTANCE, "sample_rate", 24000),
			)

		if require_feature_encoders:
			_load_local_s3_tokenizer(_MODEL_INSTANCE)
			_MODEL_INSTANCE._ensure_tokenizers_loaded()
		else:
			_MODEL_INSTANCE._ensure_model_loaded()
			_ensure_text_tokenizer_loaded(_MODEL_INSTANCE)

		return _MODEL_INSTANCE


def _normalize_audio_to_wav(source_bytes: bytes, source_filename: str, dest_wav: Path, sample_rate: int = 24000) -> float:
	"""Converts any uploaded or local audio clip to clean 24kHz mono 16-bit PCM WAV and returns its duration."""
	if not source_bytes:
		raise ValueError("Reference audio payload is empty.")

	dest_wav.parent.mkdir(parents=True, exist_ok=True)
	suffix = Path(source_filename or "recording.webm").suffix.lower() or ".webm"

	with tempfile.TemporaryDirectory(prefix="cosyvoice-norm-") as tmp_dir:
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


def _extract_and_save_cosyvoice3_features(ref_wav: Path, feature_path: Path) -> None:
	"""Extracts speaker embedding, S3 speech tokens, and 80-mel features and persists them to safetensors."""
	import librosa
	import mlx.core as mx
	from scipy.signal import resample

	from mlx_audio.codec.models.s3gen.mel import mel_spectrogram as cosyvoice_mel_spectrogram
	from mlx_audio.codec.models.s3tokenizer import log_mel_spectrogram_compat as log_mel_spectrogram
	from mlx_audio.tts.generate import load_audio

	model = _get_loaded_model(require_feature_encoders=True)
	sample_rate = int(getattr(model, "sample_rate", 24000))

	ref_audio_mx = load_audio(str(ref_wav), sample_rate=sample_rate)
	ref_audio_np = np.asarray(ref_audio_mx, dtype=np.float32).reshape(-1)

	# Enforce CosyVoice3 30-second prompt ceiling and trim edge silence before encoding.
	max_ref_samples = int(30 * sample_rate)
	if ref_audio_np.shape[0] > max_ref_samples:
		ref_audio_np = ref_audio_np[:max_ref_samples]

	ref_audio_np, _ = librosa.effects.trim(
		ref_audio_np,
		top_db=60,
		frame_length=int(0.025 * sample_rate),
		hop_length=int(0.0125 * sample_rate),
	)
	if ref_audio_np.shape[0] < int(0.5 * sample_rate):
		raise ValueError("Reference audio is too short or silent after trimming; please record 5-10 seconds clearly.")

	ref_audio_16k_np = resample(ref_audio_np, int(len(ref_audio_np) * 16000 / sample_rate))
	ref_audio_16k = mx.array(ref_audio_16k_np, dtype=mx.float32)

	mel_128 = log_mel_spectrogram(ref_audio_16k, n_mels=128)
	mel_128 = mx.expand_dims(mel_128, 0)
	mel_len_128 = mx.array([mel_128.shape[2]])

	with _MODEL_LOCK:
		speech_tokens, speech_token_lens = model._s3_tokenizer(mel_128, mel_len_128)
		ref_audio_24k = mx.array(ref_audio_np, dtype=mx.float32)
		mel_80 = cosyvoice_mel_spectrogram(
			ref_audio_24k,
			n_fft=1920,
			num_mels=80,
			sampling_rate=24000,
			hop_size=480,
			win_size=1920,
			fmin=0,
			fmax=8000,
			center=False,
		)
		mel_80 = mx.swapaxes(mel_80, 1, 2)

		token_len = int(speech_token_lens[0])
		max_mel_len = int(mel_80.shape[1])
		if max_mel_len < token_len * 2:
			token_len = max_mel_len // 2
		mel_len = token_len * 2

		prompt_mel = mel_80[:, :mel_len, :]
		prompt_speech_token = speech_tokens[:, :token_len]
		speaker_embedding = model._speaker_encoder(ref_audio_16k, sample_rate=16000)
		mx.eval(prompt_speech_token, prompt_mel, speaker_embedding)

	feature_path.parent.mkdir(parents=True, exist_ok=True)
	mx.save_safetensors(
		str(feature_path),
		{
			"prompt_speech_token": prompt_speech_token,
			"prompt_mel": prompt_mel,
			"speaker_embedding": speaker_embedding,
		},
	)
	logger.info("Persisted CosyVoice3 speaker features: %s", feature_path)


def _format_cosyvoice3_ref_text(ref_text: str | None) -> str | None:
	"""Normalizes reference transcript with the CosyVoice3 end-of-prompt marker when absent."""
	clean_text = (ref_text or "").strip()
	if not clean_text:
		return None
	if "<|endofprompt|>" in clean_text:
		return clean_text
	return f"You are a helpful assistant.<|endofprompt|>{clean_text}"


def _format_cosyvoice3_instruct_text(instruct_text: str | None) -> str | None:
	"""Adds the system prefix CosyVoice3 was trained with; without it the instruction itself is read aloud.

	The end-of-prompt marker is left out because each synthesis path appends it.
	"""
	clean_text = (instruct_text or "").replace("<|endofprompt|>", "").strip()
	if not clean_text:
		return None
	if clean_text.startswith("You are a helpful assistant."):
		return clean_text
	return f"You are a helpful assistant. {clean_text}"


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
		engine=ENGINE_NAME if feature_path.is_file() else str(meta.get("engine") or "raw"),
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
	"""Normalizes reference audio, extracts CosyVoice3 speaker features, and persists the voice profile."""
	raw_label = (display_name or "").strip() or (voice_id or "").strip()
	clean_voice_id = _derive_voice_id(voice_id or raw_label)
	voice_dir = resolve_voices_dir() / clean_voice_id
	voice_dir.mkdir(parents=True, exist_ok=True)

	ref_wav = voice_dir / "ref.wav"
	feature_path = voice_dir / FEATURE_FILENAME
	ref_duration = _normalize_audio_to_wav(ref_bytes, ref_filename, ref_wav, sample_rate=24000)

	_extract_and_save_cosyvoice3_features(ref_wav, feature_path)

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
	logger.info("Registered voice profile '%s' (ref_duration=%.2fs)", clean_voice_id, ref_duration)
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
	"""Lists all persisted voice profiles under COSYVOICE_VOICES_DIR sorted newest first."""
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


def get_voice(voice_id: str) -> VoiceProfileVo:
	"""Returns a single persisted voice profile by voice_id."""
	clean_id = _validate_voice_id(voice_id)
	profile = _read_voice_profile(resolve_voices_dir() / clean_id)
	if profile is None:
		raise FileNotFoundError(f"Voice profile not found: {clean_id}")
	return profile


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
	"""Resolves either an explicit destination WAV path or a generated name inside COSYVOICE_OUTPUT_DIR."""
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
	return out_dir / f"cosyvoice_{timestamp}.wav"


def _write_speech_wav(waveform: np.ndarray, sample_rate: int, output_path: Path, speed: float) -> float:
	"""Writes the speech WAV at the requested speed and returns its duration, because the model itself ignores speed."""
	if abs(speed - 1.0) <= SPEED_NOOP_EPSILON:
		sf.write(str(output_path), waveform, sample_rate, subtype="PCM_16")
		return round(float(waveform.shape[0]) / float(sample_rate), 3)

	# Two equal steps keep each one inside ffmpeg's 0.5-2.0 range for every speed the request allows.
	step = speed ** 0.5
	with tempfile.TemporaryDirectory(prefix="cosyvoice-speed-") as tmp_dir:
		raw_wav = Path(tmp_dir) / "raw.wav"
		changed_wav = Path(tmp_dir) / "changed.wav"
		sf.write(str(raw_wav), waveform, sample_rate, subtype="PCM_16")
		subprocess.run(
			[
				"ffmpeg",
				"-y",
				"-i",
				str(raw_wav),
				"-filter:a",
				f"atempo={step:.6g},atempo={step:.6g}",
				"-ar",
				str(sample_rate),
				"-c:a",
				"pcm_s16le",
				str(changed_wav),
			],
			stdout=subprocess.DEVNULL,
			stderr=subprocess.PIPE,
			check=True,
			timeout=60,
		)
		shutil.move(str(changed_wav), str(output_path))
	return round(float(sf.info(str(output_path)).duration), 3)


def get_health() -> HealthVo:
	"""Returns current local TTS service health, model state, and registered voice count."""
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


def _synthesize_with_persisted_voice(voice_id: str, req: SynthesizeReq) -> SynthesizeVo:
	"""Synthesizes speech directly from persisted CosyVoice3 speaker feature safetensors."""
	import mlx.core as mx

	start_ts = time.perf_counter()
	clean_id = _validate_voice_id(voice_id)
	voice_dir = resolve_voices_dir() / clean_id
	profile = _read_voice_profile(voice_dir)
	if profile is None:
		raise FileNotFoundError(f"Voice profile not found: {clean_id}. Register it first via /api/v1/voices or register_voice.sh.")

	feature_path = voice_dir / FEATURE_FILENAME
	if not _is_feature_current(feature_path, voice_dir / "ref.wav"):
		# Extract CosyVoice3 features when another engine created or re-recorded this shared voice.
		logger.info("Building CosyVoice3 features lazily for existing voice profile '%s'...", clean_id)
		_extract_and_save_cosyvoice3_features(voice_dir / "ref.wav", feature_path)

	tensors = mx.load(str(feature_path))
	prompt_speech_token = tensors["prompt_speech_token"]
	prompt_mel = tensors["prompt_mel"]
	speaker_embedding = tensors["speaker_embedding"]
	prompt_speech_token_len = mx.array([int(prompt_speech_token.shape[1])], dtype=mx.int32)
	prompt_mel_len = mx.array([int(prompt_mel.shape[1])], dtype=mx.int32)

	model = _get_loaded_model(require_feature_encoders=False)
	model_id = resolve_model_id()
	sample_rate = int(getattr(model, "sample_rate", 24000))

	text_tokens = model._tokenizer.encode(req.text.strip(), add_special_tokens=False)
	text_array = mx.array([text_tokens], dtype=mx.int32)
	text_len = mx.array([len(text_tokens)], dtype=mx.int32)

	clean_instruct = _format_cosyvoice3_instruct_text(req.instruct_text)
	effective_ref_text = req.ref_text if req.ref_text is not None else profile.ref_text
	formatted_ref_text = _format_cosyvoice3_ref_text(effective_ref_text)

	mode = "instruct" if clean_instruct else ("zero_shot" if formatted_ref_text else "cross_lingual")
	logger.info("Synthesizing speech via voice_id='%s' (chars=%d, mode=%s, speed=%.2f)", clean_id, len(req.text), mode, req.speed)

	with _MODEL_LOCK:
		if clean_instruct:
			instruct_tokens = model._tokenizer.encode(f"{clean_instruct}<|endofprompt|>", add_special_tokens=False)
			instruct_array = mx.array([instruct_tokens], dtype=mx.int32)
			instruct_len = mx.array([len(instruct_tokens)], dtype=mx.int32)
			audio_mx = model._model.synthesize_instruct(
				text=text_array,
				text_len=text_len,
				instruct_text=instruct_array,
				instruct_text_len=instruct_len,
				prompt_speech_token=prompt_speech_token,
				prompt_speech_token_len=prompt_speech_token_len,
				prompt_mel=prompt_mel,
				prompt_mel_len=prompt_mel_len,
				speaker_embedding=speaker_embedding,
				sampling=25,
				max_token_text_ratio=20.0,
				min_token_text_ratio=2.0,
			)
		elif formatted_ref_text:
			prompt_tokens = model._tokenizer.encode(formatted_ref_text, add_special_tokens=False)
			prompt_array = mx.array([prompt_tokens], dtype=mx.int32)
			prompt_len = mx.array([len(prompt_tokens)], dtype=mx.int32)
			audio_mx = model._model.synthesize(
				text=text_array,
				text_len=text_len,
				prompt_text=prompt_array,
				prompt_text_len=prompt_len,
				prompt_speech_token=prompt_speech_token,
				prompt_speech_token_len=prompt_speech_token_len,
				prompt_mel=prompt_mel,
				prompt_mel_len=prompt_mel_len,
				speaker_embedding=speaker_embedding,
				sampling=25,
				max_token_text_ratio=20.0,
				min_token_text_ratio=2.0,
			)
		else:
			audio_mx = model._model.synthesize_cross_lingual(
				text=text_array,
				text_len=text_len,
				prompt_speech_token=prompt_speech_token,
				prompt_speech_token_len=prompt_speech_token_len,
				prompt_mel=prompt_mel,
				prompt_mel_len=prompt_mel_len,
				speaker_embedding=speaker_embedding,
				sampling=25,
				max_token_text_ratio=20.0,
				min_token_text_ratio=2.0,
			)
		mx.eval(audio_mx)

	waveform = np.asarray(audio_mx.squeeze(), dtype=np.float32).reshape(-1)
	if waveform.size == 0:
		raise RuntimeError("CosyVoice3 returned empty audio output.")

	output_path = _build_output_path(req.output_name, req.output_path)
	duration_seconds = _write_speech_wav(waveform, sample_rate, output_path, req.speed)
	elapsed_seconds = round(time.perf_counter() - start_ts, 3)
	logger.info("Synthesized WAV saved: %s (voice_id=%s, duration=%.2fs, elapsed=%.2fs)", output_path, clean_id, duration_seconds, elapsed_seconds)

	out_dir = resolve_output_dir().resolve()
	audio_url = f"/api/v1/tts/files/{output_path.name}" if output_path.resolve().is_relative_to(out_dir) else ""
	return SynthesizeVo(
		voice_id=clean_id,
		audio_path=str(output_path),
		audio_url=audio_url,
		sample_rate=sample_rate,
		duration_seconds=duration_seconds,
		elapsed_seconds=elapsed_seconds,
		model_id=model_id,
	)


def synthesize_speech(req: SynthesizeReq) -> SynthesizeVo:
	"""Synthesizes speech using a persisted voice_id (preferred) or ad-hoc reference audio."""
	target_voice_id = (req.voice_id or resolve_default_voice_id() or "").strip()
	if target_voice_id:
		return _synthesize_with_persisted_voice(target_voice_id, req)

	if not req.ref_audio or not req.ref_audio.strip():
		raise ValueError("Provide either 'voice_id' (recommended) or 'ref_audio'.")

	# Ad-hoc synthesis path when caller supplies a one-off ref_audio without registering a profile.
	start_ts = time.perf_counter()
	model = _get_loaded_model(require_feature_encoders=True)
	model_id = resolve_model_id()
	sample_rate = int(getattr(model, "sample_rate", 24000))

	src_audio = Path(req.ref_audio).expanduser().resolve()
	if not src_audio.is_file():
		raise FileNotFoundError(f"Reference audio file not found: {src_audio}")

	with tempfile.TemporaryDirectory(prefix="cosyvoice-adhoc-") as tmp_dir:
		norm_wav = Path(tmp_dir) / "ref.wav"
		_normalize_audio_to_wav(src_audio.read_bytes(), src_audio.name, norm_wav, sample_rate=sample_rate)
		from mlx_audio.tts.generate import load_audio

		ref_audio_mx = load_audio(str(norm_wav), sample_rate=sample_rate)
		formatted_ref_text = _format_cosyvoice3_ref_text(req.ref_text)
		clean_instruct = _format_cosyvoice3_instruct_text(req.instruct_text)

		chunks: list[np.ndarray] = []
		with _MODEL_LOCK:
			for result in model.generate(
				text=req.text.strip(),
				ref_audio=ref_audio_mx,
				ref_text=formatted_ref_text,
				instruct_text=clean_instruct,
				stt_model=None,
				verbose=False,
			):
				chunk_np = np.asarray(result.audio, dtype=np.float32).reshape(-1)
				if chunk_np.size > 0:
					chunks.append(chunk_np)

	if not chunks:
		raise RuntimeError("CosyVoice3 returned empty audio output.")

	waveform = np.concatenate(chunks, axis=0)
	output_path = _build_output_path(req.output_name, req.output_path)
	duration_seconds = _write_speech_wav(waveform, sample_rate, output_path, req.speed)
	elapsed_seconds = round(time.perf_counter() - start_ts, 3)
	out_dir = resolve_output_dir().resolve()
	audio_url = f"/api/v1/tts/files/{output_path.name}" if output_path.resolve().is_relative_to(out_dir) else ""
	return SynthesizeVo(
		voice_id="ad-hoc",
		audio_path=str(output_path),
		audio_url=audio_url,
		sample_rate=sample_rate,
		duration_seconds=duration_seconds,
		elapsed_seconds=elapsed_seconds,
		model_id=model_id,
	)


def resolve_output_audio_file(filename: str) -> Path:
	"""Resolves a safe WAV file path strictly inside the configured output directory."""
	out_dir = resolve_output_dir()
	safe_name = Path(filename).name
	if not safe_name or safe_name != filename or Path(safe_name).suffix.lower() != ".wav":
		raise ValueError("Invalid audio filename.")
	target = (out_dir / safe_name).resolve()
	if not target.is_relative_to(out_dir.resolve()) or not target.is_file():
		raise FileNotFoundError(f"Audio file not found: {safe_name}")
	return target


def list_output_audio_files() -> list[AudioFileVo]:
	"""Lists generated WAV files in output/audio/cosyvoice sorted newest first."""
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
