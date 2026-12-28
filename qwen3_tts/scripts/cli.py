from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
	sys.path.insert(0, str(_REPO_ROOT))

from qwen3_tts.core import tts_service
from qwen3_tts.model.req import RegisterVoiceReq, SynthesizeReq


def build_parser() -> argparse.ArgumentParser:
	"""Builds the argument parser for standalone Qwen3-TTS local CLI commands."""
	parser = argparse.ArgumentParser(description="Standalone Qwen3-TTS local CLI.")
	sub = parser.add_subparsers(dest="command", required=True)

	reg = sub.add_parser("register", help="Extract and persist Qwen3-TTS speaker features for a voice_id.")
	reg.add_argument("--voice-id", required=True, help="Unique voice identifier or display name.")
	reg.add_argument("--ref-audio", required=True, help="Path to 3-15s reference audio file.")
	reg.add_argument("--ref-text", default="", help="Exact transcript of ref-audio.")
	reg.add_argument("--display-name", default="", help="Optional display name.")

	sub.add_parser("list", help="List persisted voice profiles as JSON.")

	syn = sub.add_parser("synthesize", help="Synthesize WAV audio using a persisted voice_id.")
	syn.add_argument("--voice-id", required=True, help="Registered voice profile ID.")
	syn.add_argument("--text", required=True, help="Text content to synthesize.")
	syn.add_argument("--out", default="", help="Optional explicit destination WAV path.")
	syn.add_argument("--output-name", default="", help="Optional output file stem under QWEN3_TTS_OUTPUT_DIR.")
	syn.add_argument("--lang", default="", help="Optional language code (default 'auto').")
	syn.add_argument("--speed", type=float, default=1.0, help="Speech speed multiplier.")
	return parser


def run_cli(argv: list[str] | None = None) -> None:
	"""Executes standalone Qwen3-TTS local CLI commands for shell and video pipeline invocation."""
	logging.basicConfig(
		level=logging.INFO,
		format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
		stream=sys.stderr,
	)
	args = build_parser().parse_args(argv)
	if args.command == "register":
		req = RegisterVoiceReq(
			voice_id=args.voice_id,
			ref_audio=args.ref_audio,
			ref_text=args.ref_text,
			display_name=args.display_name or None,
		)
		profile = tts_service.register_voice(req)
		print(json.dumps(profile.model_dump(), ensure_ascii=False, indent=2))
	elif args.command == "list":
		profiles = [item.model_dump() for item in tts_service.list_voices()]
		print(json.dumps(profiles, ensure_ascii=False, indent=2))
	else:
		req = SynthesizeReq(
			voice_id=args.voice_id,
			text=args.text,
			lang_code=args.lang or None,
			speed=args.speed,
			output_name=args.output_name or None,
			output_path=args.out or None,
		)
		result = tts_service.synthesize_speech(req)
		print(json.dumps(result.model_dump(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
	run_cli()
