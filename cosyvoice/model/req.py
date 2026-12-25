from __future__ import annotations

from pydantic import BaseModel, Field


class RegisterVoiceReq(BaseModel):
	"""Request payload for registering a persisted CosyVoice speaker profile from a local audio file."""

	# Unique voice profile identifier (letters, digits, hyphens, underscores).
	voice_id: str = Field(..., min_length=1, max_length=64)
	# Optional human-readable display label for the voice profile.
	display_name: str | None = Field(default=None, max_length=64)
	# Path to a clean 5-10s reference audio clip.
	ref_audio: str = Field(..., min_length=1)
	# Exact transcript spoken inside ref_audio for high-accuracy zero-shot alignment.
	ref_text: str = Field(default="")


class SynthesizeReq(BaseModel):
	"""Request payload for synthesizing speech with a persisted voice_id or ad-hoc reference audio."""

	# Target text content to synthesize into speech.
	text: str = Field(..., min_length=1)
	# Persisted voice profile ID created via /api/v1/voices or register_voice.sh.
	voice_id: str | None = Field(default=None)
	# Optional ad-hoc reference audio path when not using a persisted voice_id.
	ref_audio: str | None = Field(default=None)
	# Optional exact transcript for ad-hoc ref_audio.
	ref_text: str | None = Field(default=None)
	# Optional natural language style or emotion instruction (CosyVoice3 instruct mode).
	instruct_text: str | None = Field(default=None)
	# Speech rate multiplier (1.0 is normal speed).
	speed: float = Field(default=1.0, gt=0.25, le=2.5)
	# Optional output filename stem (without .wav extension) or explicit output WAV path.
	output_name: str | None = Field(default=None)
	# Optional explicit destination WAV file path (primarily for CLI / shell automation).
	output_path: str | None = Field(default=None)
