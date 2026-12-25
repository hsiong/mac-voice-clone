from __future__ import annotations

import os

# HuggingFace or local path for the CosyVoice MLX model weights.
COSYVOICE_MODEL = os.environ.get("COSYVOICE_MODEL")
# Local HTTP host binding for the FastAPI TTS server.
COSYVOICE_HOST = os.environ.get("COSYVOICE_HOST")
# Local HTTP port binding for the FastAPI TTS server.
COSYVOICE_PORT = os.environ.get("COSYVOICE_PORT")
# Directory where persisted voice profiles (<voice_id>/meta.json, ref.wav, cosyvoice3.safetensors) are stored.
COSYVOICE_VOICES_DIR = os.environ.get("COSYVOICE_VOICES_DIR")
# Directory where synthesized WAV files are written.
COSYVOICE_OUTPUT_DIR = os.environ.get("COSYVOICE_OUTPUT_DIR")
# Optional default voice_id used when a request omits voice_id and ref_audio.
COSYVOICE_DEFAULT_VOICE_ID = os.environ.get("COSYVOICE_DEFAULT_VOICE_ID")
# Optional custom HuggingFace cache directory for storing downloaded model weights.
HF_HOME = os.environ.get("HF_HOME")
