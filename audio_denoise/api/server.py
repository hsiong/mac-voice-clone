from __future__ import annotations

import logging
import sys
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
	sys.path.insert(0, str(_REPO_ROOT))

from audio_denoise.core import denoise_service
from audio_denoise.model.vo import DenoiseVo, HealthVo


def create_app() -> FastAPI:
	"""Creates and configures the standalone AI audio denoising FastAPI service."""
	logging.basicConfig(
		level=logging.INFO,
		format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
	)
	denoise_service.log_effective_config()
	app = FastAPI(title="Standalone ClearerVoice Audio Denoise Service", version="1.0.0")
	app.add_middleware(
		CORSMiddleware,
		allow_origins=["*"],
		allow_methods=["*"],
		allow_headers=["*"],
	)

	@app.get("/health", response_model=HealthVo)
	def health() -> HealthVo:
		"""Returns liveness and model status of the standalone denoise service."""
		return denoise_service.get_health()

	@app.post("/api/v1/denoise", response_model=DenoiseVo)
	def denoise_upload(audio: UploadFile = File(...)) -> DenoiseVo:
		"""Denoises an uploaded audio clip and returns metadata with playback URL."""
		raw_bytes = audio.file.read()
		filename = audio.filename or "recording.webm"
		try:
			return denoise_service.denoise_bytes(raw_bytes=raw_bytes, filename=filename)
		except (FileNotFoundError, ValueError) as exc:
			raise HTTPException(status_code=400, detail=str(exc)) from exc
		except Exception as exc:
			raise HTTPException(status_code=500, detail=str(exc)) from exc

	@app.post("/api/v1/denoise/audio")
	def denoise_upload_audio(audio: UploadFile = File(...)) -> FileResponse:
		"""Denoises an uploaded audio clip and streams the clean 48kHz WAV directly."""
		raw_bytes = audio.file.read()
		filename = audio.filename or "recording.webm"
		try:
			result = denoise_service.denoise_bytes(raw_bytes=raw_bytes, filename=filename)
		except (FileNotFoundError, ValueError) as exc:
			raise HTTPException(status_code=400, detail=str(exc)) from exc
		except Exception as exc:
			raise HTTPException(status_code=500, detail=str(exc)) from exc
		wav_path = Path(result.audio_path)
		return FileResponse(path=str(wav_path), media_type="audio/wav", filename=wav_path.name)

	@app.get("/api/v1/denoise/files/{filename}")
	def get_denoised_file(filename: str) -> FileResponse:
		"""Streams a previously denoised WAV file."""
		try:
			wav_path = denoise_service.resolve_output_audio_file(filename)
		except ValueError as exc:
			raise HTTPException(status_code=400, detail=str(exc)) from exc
		except FileNotFoundError as exc:
			raise HTTPException(status_code=404, detail=str(exc)) from exc
		return FileResponse(path=str(wav_path), media_type="audio/wav", filename=wav_path.name)

	return app


app = create_app()


if __name__ == "__main__":
	import uvicorn

	bind_host = denoise_service.resolve_host()
	bind_port = denoise_service.resolve_port()
	uvicorn.run(app, host=bind_host, port=bind_port)
