from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
	sys.path.insert(0, str(_REPO_ROOT))

from audio_denoise.core import denoise_service


def run_cli() -> None:
	"""Runs standalone ClearerVoice MossFormer2_SE_48K audio denoising from the command line."""
	logging.basicConfig(
		level=logging.INFO,
		format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
		stream=sys.stderr,
	)
	parser = argparse.ArgumentParser(description="Standalone ClearerVoice MossFormer2_SE_48K CLI.")
	parser.add_argument("input", help="Path to noisy input audio file (wav/mp3/m4a/webm).")
	parser.add_argument("output", nargs="?", default="", help="Optional destination WAV path.")
	args = parser.parse_args()

	result = denoise_service.denoise_file(args.input, output_path=args.output or None)
	print(json.dumps(result.model_dump(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
	run_cli()
