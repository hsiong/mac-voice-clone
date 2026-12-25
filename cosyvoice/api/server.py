from __future__ import annotations

import logging
import sys
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

_REPO_ROOT = Path(__file__).resolve().parents[2]
_WEB_INDEX = Path(__file__).resolve().parents[1] / "web" / "index.html"
if str(_REPO_ROOT) not in sys.path:
	sys.path.insert(0, str(_REPO_ROOT))

from cosyvoice.core import tts_service
from cosyvoice.model.req import SynthesizeReq
from cosyvoice.model.vo import AudioFileVo, DeleteVoiceVo, HealthVo, SynthesizeVo, VoiceProfileVo


def create_app() -> FastAPI:
	"""Creates and configures the standalone local CosyVoice FastAPI application."""
	logging.basicConfig(
		level=logging.INFO,
		format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
	)
	tts_service.log_effective_config()
	app = FastAPI(title="Standalone Local CosyVoice3 Service", version="2.0.0")
	app.add_middleware(
		CORSMiddleware,
		allow_origins=["*"],
		allow_methods=["*"],
		allow_headers=["*"],
	)

	@app.get("/")
	def index() -> FileResponse:
		"""Serves the lightweight two-stage voice registration and synthesis UI."""
		if not _WEB_INDEX.is_file():
			raise HTTPException(status_code=404, detail="Frontend page not found.")
		return FileResponse(path=str(_WEB_INDEX), media_type="text/html; charset=utf-8")

	@app.get("/health", response_model=HealthVo)
	def health() -> HealthVo:
		"""Returns local TTS service liveness, loaded model state, and voice count."""
		return tts_service.get_health()

	@app.get("/api/v1/voices", response_model=list[VoiceProfileVo])
	def list_voices() -> list[VoiceProfileVo]:
		"""Lists all persisted voice profiles."""
		return tts_service.list_voices()

	@app.post("/api/v1/voices", response_model=VoiceProfileVo)
	def register_voice(
		name: str = Form(""),
		voice_id: str = Form(""),
		ref_text: str = Form(""),
		ref_audio: UploadFile = File(...),
	) -> VoiceProfileVo:
		"""Extracts and persists CosyVoice3 speaker features for reusable synthesis."""
		raw_bytes = ref_audio.file.read()
		filename = ref_audio.filename or "recording.webm"
		effective_name = name.strip() or voice_id.strip()
		try:
			return tts_service.register_voice_from_bytes(
				voice_id=voice_id.strip() or effective_name,
				ref_filename=filename,
				ref_bytes=raw_bytes,
				ref_text=ref_text,
				display_name=effective_name,
			)
		except (FileNotFoundError, ValueError) as exc:
			raise HTTPException(status_code=400, detail=str(exc)) from exc
		except Exception as exc:
			raise HTTPException(status_code=500, detail=str(exc)) from exc

	@app.delete("/api/v1/voices/{voice_id}", response_model=DeleteVoiceVo)
	def delete_voice(voice_id: str) -> DeleteVoiceVo:
		"""Removes a persisted voice profile directory."""
		try:
			deleted = tts_service.delete_voice(voice_id)
		except ValueError as exc:
			raise HTTPException(status_code=400, detail=str(exc)) from exc
		except FileNotFoundError as exc:
			raise HTTPException(status_code=404, detail=str(exc)) from exc
		return DeleteVoiceVo(voice_id=voice_id, deleted=deleted)

	@app.get("/api/v1/voices/{voice_id}/ref.wav")
	def get_voice_ref_audio(voice_id: str) -> FileResponse:
		"""Streams the normalized 24kHz reference WAV for a registered voice profile."""
		try:
			wav_path = tts_service.resolve_voice_ref_audio(voice_id)
		except ValueError as exc:
			raise HTTPException(status_code=400, detail=str(exc)) from exc
		except FileNotFoundError as exc:
			raise HTTPException(status_code=404, detail=str(exc)) from exc
		return FileResponse(path=str(wav_path), media_type="audio/wav", filename=f"{voice_id}_ref.wav")

	@app.post("/api/v1/tts/synthesize", response_model=SynthesizeVo)
	def synthesize(payload: SynthesizeReq) -> SynthesizeVo:
		"""Synthesizes speech using a persisted voice_id (or ad-hoc ref_audio) and returns metadata."""
		request_obj = SynthesizeReq.model_validate(payload)
		try:
			return tts_service.synthesize_speech(request_obj)
		except (FileNotFoundError, ValueError) as exc:
			raise HTTPException(status_code=400, detail=str(exc)) from exc
		except Exception as exc:
			raise HTTPException(status_code=500, detail=str(exc)) from exc

	@app.post("/api/v1/tts/synthesize/audio")
	def synthesize_audio_file(payload: SynthesizeReq) -> FileResponse:
		"""Synthesizes speech and streams the generated WAV file directly."""
		request_obj = SynthesizeReq.model_validate(payload)
		try:
			result = tts_service.synthesize_speech(request_obj)
		except (FileNotFoundError, ValueError) as exc:
			raise HTTPException(status_code=400, detail=str(exc)) from exc
		except Exception as exc:
			raise HTTPException(status_code=500, detail=str(exc)) from exc
		wav_path = Path(result.audio_path)
		return FileResponse(path=str(wav_path), media_type="audio/wav", filename=wav_path.name)

	@app.get("/api/v1/tts/files", response_model=list[AudioFileVo])
	def list_audio_files() -> list[AudioFileVo]:
		"""Lists local WAV files in output/audio/cosyvoice for direct browser audition."""
		return tts_service.list_output_audio_files()

	@app.get("/api/v1/tts/files/{filename}")
	def get_audio_file(filename: str) -> FileResponse:
		"""Streams a generated WAV file from the local output directory."""
		try:
			wav_path = tts_service.resolve_output_audio_file(filename)
		except ValueError as exc:
			raise HTTPException(status_code=400, detail=str(exc)) from exc
		except FileNotFoundError as exc:
			raise HTTPException(status_code=404, detail=str(exc)) from exc
		return FileResponse(path=str(wav_path), media_type="audio/wav", filename=wav_path.name)

	return app


app = create_app()


if __name__ == "__main__":
	import uvicorn

	bind_host = tts_service.resolve_host()
	bind_port = tts_service.resolve_port()
	uvicorn.run(app, host=bind_host, port=bind_port)
