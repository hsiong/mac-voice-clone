from __future__ import annotations

from pydantic import BaseModel


class HealthVo(BaseModel):
	"""Health check response for the standalone AI audio denoising service."""

	# Current service status string.
	status: str
	# Active ClearerVoice model name.
	model: str
	# Whether weights are currently loaded in memory.
	model_loaded: bool


class DenoiseVo(BaseModel):
	"""Metadata response describing a denoised WAV output file."""

	# Absolute path to the saved denoised WAV file.
	audio_path: str
	# Relative HTTP URL for browser playback or download.
	audio_url: str
	# Audio sample rate in Hz (48000 for MossFormer2_SE_48K).
	sample_rate: int
	# Measured duration of the denoised audio in seconds.
	duration_seconds: float
	# End-to-end denoising elapsed time in seconds.
	elapsed_seconds: float
	# Model name used for denoising.
	model: str
