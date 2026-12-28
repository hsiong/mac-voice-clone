# 配置和接口

[English](../reference.md) | 简体中文

[返回 README](README-cn.md)

## 配置

启动服务前设置以下环境变量，不设置时使用默认值。

| 用途 | 原声还原（`cosyvoice/`） | 音色美化（`qwen3_tts/`） | 降噪（`audio_denoise/`） |
| --- | --- | --- | --- |
| 监听地址，默认 `127.0.0.1` | `COSYVOICE_HOST` | `QWEN3_TTS_HOST` | `DENOISE_HOST` |
| 端口，默认 8010 / 8011 / 8012 | `COSYVOICE_PORT` | `QWEN3_TTS_PORT` | `DENOISE_PORT` |
| 模型 | `COSYVOICE_MODEL` | `QWEN3_TTS_MODEL` | `DENOISE_MODEL` |
| 声音保存目录，默认 `output/audio/voices/` | `COSYVOICE_VOICES_DIR` | `QWEN3_TTS_VOICES_DIR` | |
| 音频输出目录，默认在 `output/audio/` 下 | `COSYVOICE_OUTPUT_DIR` | `QWEN3_TTS_OUTPUT_DIR` | `DENOISE_OUTPUT_DIR` |

- 网页使用默认端口。改了端口，需要同步修改 `cosyvoice/web/index.html`。
- 两种效果的声音保存目录相同时，才能共用声音。

其他配置见各服务的 `config/settings.py`。

## 接口

服务运行时可以打开交互式文档：[8010](http://127.0.0.1:8010/docs)、[8011](http://127.0.0.1:8011/docs)、[8012](http://127.0.0.1:8012/docs)。

| 服务 | 接口 | 作用 |
| --- | --- | --- |
| 全部 | `GET /health` | 查看服务状态 |
| 8010、8011 | `GET /api/v1/voices` | 列出保存的声音 |
| 8010、8011 | `POST /api/v1/voices` | 上传录音并保存声音 |
| 8010、8011 | `DELETE /api/v1/voices/{voice_id}` | 删除声音 |
| 8010、8011 | `GET /api/v1/voices/{voice_id}/ref.wav` | 获取保存的录音 |
| 8010、8011 | `POST /api/v1/tts/synthesize` | 生成语音，返回文件信息 |
| 8010、8011 | `POST /api/v1/tts/synthesize/audio` | 生成语音，直接返回 WAV |
| 8010、8011 | `GET /api/v1/tts/files` | 列出生成的文件 |
| 8010、8011 | `GET /api/v1/tts/files/{filename}` | 获取生成的文件 |
| 8012 | `POST /api/v1/denoise` | 降噪，返回文件信息 |
| 8012 | `POST /api/v1/denoise/audio` | 降噪，直接返回 WAV |
| 8012 | `GET /api/v1/denoise/files/{filename}` | 获取降噪后的文件 |

8010 与 8011 端口的 `POST /api/v1/tts/synthesize` 和 `/api/v1/tts/synthesize/audio` 均支持可选的 `speed` 语速倍率参数，范围为 `(0.25, 2.5]`（默认 `1.0`）。8010 端口还支持可选的 `instruct_text`，用一句简短的话指定语气，例如 `请非常开心地说一句话。`。

示例：

```bash
curl -X POST http://127.0.0.1:8010/api/v1/tts/synthesize/audio \
  -H "Content-Type: application/json" \
  -d '{"voice_id": "my_voice", "text": "要朗读的文字"}' \
  -o result.wav
```
