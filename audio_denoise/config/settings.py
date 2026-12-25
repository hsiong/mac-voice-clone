from __future__ import annotations

import os

# ClearerVoice speech enhancement model name (default MossFormer2_SE_48K, Apache-2.0).
DENOISE_MODEL = os.environ.get("DENOISE_MODEL")
# Local HTTP host binding for the standalone denoise FastAPI server.
DENOISE_HOST = os.environ.get("DENOISE_HOST")
# Local HTTP port binding for the standalone denoise FastAPI server.
DENOISE_PORT = os.environ.get("DENOISE_PORT")
# Directory where denoised WAV artifacts are written when output_path is omitted.
DENOISE_OUTPUT_DIR = os.environ.get("DENOISE_OUTPUT_DIR")
