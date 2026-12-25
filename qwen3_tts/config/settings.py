from __future__ import annotations

import os

# HuggingFace / ModelScope repo or local path for Qwen3-TTS Base MLX weights (Apache-2.0).
QWEN3_TTS_MODEL = os.environ.get("QWEN3_TTS_MODEL")
# Local HTTP host binding for the standalone Qwen3-TTS FastAPI server.
QWEN3_TTS_HOST = os.environ.get("QWEN3_TTS_HOST")
# Local HTTP port binding for the standalone Qwen3-TTS FastAPI server (default 8011).
QWEN3_TTS_PORT = os.environ.get("QWEN3_TTS_PORT")
# Shared voice profiles directory (<voice_id>/meta.json, ref.wav, qwen3_tts.safetensors).
QWEN3_TTS_VOICES_DIR = os.environ.get("QWEN3_TTS_VOICES_DIR")
# Output directory where synthesized WAV files are saved.
QWEN3_TTS_OUTPUT_DIR = os.environ.get("QWEN3_TTS_OUTPUT_DIR")
# Optional default voice_id used when a request omits voice_id and ref_audio.
QWEN3_TTS_DEFAULT_VOICE_ID = os.environ.get("QWEN3_TTS_DEFAULT_VOICE_ID")
# Optional language code passed to Qwen3-TTS (default 'auto').
QWEN3_TTS_LANG = os.environ.get("QWEN3_TTS_LANG")
