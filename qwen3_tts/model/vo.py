from __future__ import annotations

from pydantic import BaseModel


class VoiceProfileVo(BaseModel):
	"""Persisted voice speaker profile with pre-extracted Qwen3-TTS feature tensors."""

	# Unique voice profile identifier.
	voice_id: str
	# Human-readable display label.
	display_name: str
	# Engine identifier that produced the feature tensor file.
	engine: str
	# Exact transcript associated with the normalized reference clip.
	ref_text: str
	# Absolute path to the normalized 24kHz reference WAV file.
	ref_audio_path: str
	# Relative HTTP URL to audition the saved reference WAV.
	ref_audio_url: str
	# Absolute path to the pre-extracted Qwen3-TTS speaker feature safetensors file.
	feature_path: str
	# Measured reference audio duration in seconds.
	ref_duration_seconds: float
	# Creation/update timestamp in local time.
	updated_at: str


class SynthesizeVo(BaseModel):
	"""Response object describing a synthesized audio artifact."""

	# Voice profile identifier used (or 'ad-hoc' when using direct ref_audio).
	voice_id: str
	# Absolute path to the generated WAV file.
	audio_path: str
	# Relative HTTP URL for direct browser playback or download.
	audio_url: str = ""
	# Audio sample rate in Hz.
	sample_rate: int
	# Measured duration of the synthesized audio in seconds.
	duration_seconds: float
	# End-to-end synthesis elapsed time in seconds.
	elapsed_seconds: float
	# Model identifier used for synthesis.
	model_id: str


class HealthVo(BaseModel):
	"""Health check response for the standalone Qwen3-TTS service."""

	# Current service status string.
	status: str
	# Engine identifier.
	engine: str
	# Configured model identifier.
	model_id: str
	# Whether the model weights are currently loaded in memory.
	model_loaded: bool
	# Number of persisted voice profiles currently available.
	voice_count: int


class AudioFileVo(BaseModel):
	"""Metadata item for an audio file available for browser audition."""

	# WAV file name under output/audio/qwen3_tts.
	name: str
	# Relative playback/download URL.
	url: str
	# File size in kilobytes.
	size_kb: float
	# Last modified timestamp in local time.
	updated_at: str


class DeleteVoiceVo(BaseModel):
	"""Response object confirming deletion of a persisted voice profile."""

	# Deleted voice identifier.
	voice_id: str
	# Whether the profile directory was removed.
	deleted: bool
