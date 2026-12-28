# Mac Voice Clone

English | [简体中文](docs/zh-CN/README-cn.md)

Record a short sample of your voice on an Apple silicon Mac, then have that voice read any text you type. Recording, noise reduction and speech generation all run on your own machine.

> **Authorized audio only.** Use your own voice or recordings for which you have the speaker’s explicit consent to clone their voice and any other required permission to use the recording. [Authorized use and disclaimer](#authorized-use-and-disclaimer)

[![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue)](LICENSE)
![Platform: Apple silicon Mac](https://img.shields.io/badge/platform-Apple%20silicon%20Mac-lightgrey)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)

[Quick start](#quick-start) · [Command line](#command-line) · [Configuration and API](docs/reference.md)

![The speech page: two demo voices to choose from, a text box, tone and speed menus, and a button that generates speech](docs/images/readme/generate.png)

*Pick a saved voice, type the text, choose a tone and speed if you like, and generate speech. The voice names shown are demo data. The web page is in Chinese.*

## Highlights

- **Local processing.** Your recordings are handled by services on `127.0.0.1`. The network is only needed to install dependencies and download the models.
- **Three steps in the browser.** Record or upload a sample, listen and save it, then generate speech.
- **Noise reduction you can compare.** Reduce background noise and soften coughs and breaths, then choose between the original and the cleaned version.
- **Two voice styles.** Switch between "原声还原" (closer to the original recording) and "音色美化" (a more polished tone).
- **Tone and speed.** The "原声还原" style can speak in a happy, angry, sad or soft tone; how strong it sounds varies from run to run. Both styles offer speeds from 0.75× to 2× on the page.
- **Save once, reuse later.** Both styles share the same saved voices.
- **Scriptable.** Noise reduction, saving voices and generating speech also work from the command line and over HTTP.

## Quick start

You need an Apple silicon Mac, Python 3.12, [uv](https://docs.astral.sh/uv/) and [ffmpeg](https://ffmpeg.org/). The models take about 4.3 GB of disk space, plus the Python dependencies.

**1. Install.** Each service gets its own Python environment, so nothing is installed globally.

```bash
git clone <repository-url>
cd mac-voice-clone

for name in cosyvoice qwen3_tts audio_denoise; do
  uv venv --python 3.12 "$name/.venv"
  uv pip install --python "$name/.venv/bin/python" -r "$name/requirements.txt"
done
```

**2. Start the services.**

```bash
sh scripts/restart_all.sh
```

> **Restarting deletes generated audio.** Each run removes the generated speech, noise-reduced recordings and test audio under `output/audio/`, without asking and without using the Trash. Saved voices are kept. Copy anything you need first.

**3. Open <http://127.0.0.1:8010/>** and follow the page. Each model is downloaded from ModelScope the first time it is used, so the first run takes longer.

![The recording page: a short passage to read aloud and a button that starts recording](docs/images/readme/record.png)

*Step 1: read the passage aloud, or upload a recording of the same text.*

To stop everything, run `sh scripts/stop_all.sh`. To delete generated audio without restarting, run `sh scripts/clean_cache.sh`.

## Command line

Run these from the repository root. A clear sample of 5 to 10 seconds works well.

```bash
# 1. Reduce noise (optional)
sh audio_denoise/scripts/denoise.sh sample.wav clean.wav

# 2. Save the voice, with the exact words spoken in the sample
sh cosyvoice/scripts/register_voice.sh my_voice clean.wav "The words spoken in the sample"

# 3. Generate speech
sh cosyvoice/scripts/synthesize.sh my_voice "The text to read aloud" result.wav

# With a tone instruction and a speed; use "" as the tone to change only the speed
sh cosyvoice/scripts/synthesize.sh my_voice "The text to read aloud" result.wav "请非常开心地说一句话。" 1.25
```

Saving again under the same name replaces the earlier voice. These commands use the "原声还原" style; for "音色美化", replace `cosyvoice/` with `qwen3_tts/`. That style has no tone setting: the fourth argument of its `synthesize.sh` is the language, such as `auto`, and the fifth is the speed.

## How it works

```mermaid
flowchart LR
  A[Recording or upload] --> B["Noise reduction (optional)<br/>port 8012"]
  A --> C[Saved voice]
  B --> C
  C --> D["原声还原<br/>port 8010"]
  C --> E["音色美化<br/>port 8011"]
  D --> F[WAV file]
  E --> F
```

| Directory | Role | Model |
| --- | --- | --- |
| `cosyvoice/` | Web page and the "原声还原" style | CosyVoice 3 (0.5B, 8-bit) |
| `qwen3_tts/` | The "音色美化" style | Qwen3-TTS (0.6B, 8-bit) |
| `audio_denoise/` | Noise reduction | MossFormer2 (48 kHz) |
| `scripts/` | Start and stop all services, delete generated audio | |
| `output/` | Saved voices, generated audio and logs; ignored by Git | |

Ports, models, storage locations and HTTP endpoints are listed in [Configuration and API](docs/reference.md).

## Troubleshooting

- **A service does not start.** Check its log in `output/logs/`. If a port is in use, close the program that is using it.
- **The first run is slow.** A model is probably downloading. Progress is written to `output/logs/`.
- **The microphone is unavailable.** Open the page at <http://127.0.0.1:8010/> rather than opening the HTML file directly, and allow microphone access in the browser.

## Responsible use and limits

### Authorized use and disclaimer

- **Get permission before cloning.** Use your own voice or obtain the speaker’s explicit consent specifically for voice cloning, along with any other required permission to use the recording. Stay within the scope of that permission when using or sharing the generated audio. Publicly available audio still requires permission for voice cloning under this project’s usage guidance.
- **No impersonation or fraud.** Do not use this project to impersonate anyone, commit fraud, or mislead others. In mainland China, cloning or using an identifiable voice without permission can infringe the speaker’s civil rights. Using a cloned voice to defraud someone may lead to criminal liability. [PRC Civil Code, Articles 1019 and 1023](https://www.court.gov.cn/zixun/xiangqing/233181.html) · [Supreme People’s Court case on AI voice infringement](https://www.court.gov.cn/zixun/xiangqing/467631.html) · [PRC Criminal Law, Article 266](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/bgt/art/2025/art_890f1333b6284c3cbb225c3cd2647c4b.html)
- **Label synthetic audio when publishing.** Follow the rules that apply where you publish. When using an online platform in mainland China to publish generated audio, proactively disclose that it is synthetic and use the platform’s labeling feature as required. If you deploy this project as an online deep synthesis service in mainland China, check the separate obligations for service providers, including prompting users to inform the speaker and obtain separate consent. [Measures for Labeling AI-Generated Synthetic Content, Article 10](https://www.cac.gov.cn/2025-03/14/c_1743654684782215.htm) · [Provisions on Deep Synthesis in Internet Information Services, Articles 2 and 14](https://www.cac.gov.cn/2022-12/11/c_1672221949354811.htm)

You are responsible for the audio you supply and for how you use or share what you generate. The software is provided as is. The disclaimer of warranty and limitation of liability apply as set out in [GPL-3.0, sections 15–17](LICENSE), subject to applicable law.

### Local deployment

- `output/` contains real voices. Do not commit or publish it.
- The services have no login. Keep them on `127.0.0.1` and do not expose them to the internet.

## Development

The tests load the real models, so finish the installation first:

```bash
cosyvoice/.venv/bin/python cosyvoice/test/test_cosyvoice.py
qwen3_tts/.venv/bin/python qwen3_tts/test/test_qwen3_tts.py
audio_denoise/.venv/bin/python audio_denoise/test/test_denoise.py
```

## License

The code is licensed under [GPL-3.0](LICENSE). Models and third-party packages are not included in this repository and keep their own licenses.

| Model | Used for | License |
| --- | --- | --- |
| [Fun-CosyVoice3-0.5B-2512](https://huggingface.co/FunAudioLLM/Fun-CosyVoice3-0.5B-2512) | 原声还原 | Apache-2.0 |
| [Qwen3-TTS-12Hz-0.6B-Base](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base) | 音色美化 | Apache-2.0 |
| [MossFormer2_SE_48K](https://huggingface.co/alibabasglab/MossFormer2_SE_48K) | Noise reduction | Apache-2.0 |
| [Silero VAD](https://github.com/snakers4/silero-vad) | Speech detection | MIT |

The two speech models are downloaded as MLX conversions: [Fun-CosyVoice3-0.5B-2512-8bit](https://huggingface.co/mlx-community/Fun-CosyVoice3-0.5B-2512-8bit) with [S3TokenizerV3](https://huggingface.co/mlx-community/S3TokenizerV3), and [Qwen3-TTS-12Hz-0.6B-Base-8bit](https://huggingface.co/mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit). The first two conversion pages do not state a license; the table shows the license of the original model.

## Acknowledgements

- [CosyVoice](https://github.com/QwenAudio/CosyVoice): speech model
- [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS): speech model
- [ClearerVoice-Studio](https://github.com/modelscope/ClearerVoice-Studio): noise reduction
- [Silero VAD](https://github.com/snakers4/silero-vad): speech detection
- [MLX](https://github.com/ml-explore/mlx), [mlx-audio](https://github.com/Neywa-Labs/mlx-audio) and [mlx-audio-plus](https://github.com/DePasqualeOrg/mlx-audio-plus): running the models on Apple silicon
- [FFmpeg](https://ffmpeg.org/): audio conversion and speed control
