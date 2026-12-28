# Configuration and API

English | [简体中文](zh-CN/reference-cn.md)

[Back to README](../README.md)

## Configuration

Set these environment variables before starting the services. Defaults apply when they are not set.

| Purpose | 原声还原 (`cosyvoice/`) | 音色美化 (`qwen3_tts/`) | Noise reduction (`audio_denoise/`) |
| --- | --- | --- | --- |
| Host, default `127.0.0.1` | `COSYVOICE_HOST` | `QWEN3_TTS_HOST` | `DENOISE_HOST` |
| Port, default 8010 / 8011 / 8012 | `COSYVOICE_PORT` | `QWEN3_TTS_PORT` | `DENOISE_PORT` |
| Model | `COSYVOICE_MODEL` | `QWEN3_TTS_MODEL` | `DENOISE_MODEL` |
| Saved voices, default `output/audio/voices/` | `COSYVOICE_VOICES_DIR` | `QWEN3_TTS_VOICES_DIR` | |
| Audio output, default under `output/audio/` | `COSYVOICE_OUTPUT_DIR` | `QWEN3_TTS_OUTPUT_DIR` | `DENOISE_OUTPUT_DIR` |

- The web page uses the default ports. If you change a port, also update `cosyvoice/web/index.html`.
- Both styles share voices only when their saved-voice directories are the same.

Other settings are in each service's `config/settings.py`.

## API Reference

Interactive documentation is available while the services are running: [8010](http://127.0.0.1:8010/docs), [8011](http://127.0.0.1:8011/docs), [8012](http://127.0.0.1:8012/docs).

| Service | Endpoint | Purpose |
| --- | --- | --- |
| All | `GET /health` | Service status |
| 8010, 8011 | `GET /api/v1/voices` | List saved voices |
| 8010, 8011 | `POST /api/v1/voices` | Upload a sample and save the voice |
| 8010, 8011 | `DELETE /api/v1/voices/{voice_id}` | Delete a voice |
| 8010, 8011 | `GET /api/v1/voices/{voice_id}/ref.wav` | Get the saved sample |
| 8010, 8011 | `POST /api/v1/tts/synthesize` | Generate speech and return file details |
| 8010, 8011 | `POST /api/v1/tts/synthesize/audio` | Generate speech and return the WAV |
| 8010, 8011 | `GET /api/v1/tts/files` | List generated files |
| 8010, 8011 | `GET /api/v1/tts/files/{filename}` | Get a generated file |
| 8012 | `POST /api/v1/denoise` | Reduce noise and return file details |
| 8012 | `POST /api/v1/denoise/audio` | Reduce noise and return the WAV |
| 8012 | `GET /api/v1/denoise/files/{filename}` | Get a processed file |

`POST /api/v1/tts/synthesize` and `/api/v1/tts/synthesize/audio` on ports 8010 and 8011 accept an optional `speed` multiplier in `(0.25, 2.5]` (default `1.0`). Port 8010 also accepts an optional `instruct_text`, a short tone instruction such as `请非常开心地说一句话。`.

Example:

```bash
curl -X POST http://127.0.0.1:8010/api/v1/tts/synthesize/audio \
  -H "Content-Type: application/json" \
  -d '{"voice_id": "my_voice", "text": "The text to read aloud"}' \
  -o result.wav
```
