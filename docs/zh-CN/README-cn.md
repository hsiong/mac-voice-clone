# Mac Voice Clone

[English](../../README.md) | 简体中文

## 法律声明

**使用前请先阅读。不同意或做不到以下要求的，请不要使用本项目。**

### 本项目只用来做什么

本项目是在个人电脑上运行的语音合成工具，只用于：

- 用**自己的声音**朗读文字，例如配音、有声内容、课件和无障碍朗读。
- 用**已获本人明确同意的他人声音**生成语音，并且不超出对方同意的用途和范围。
- 在满足上述条件的前提下，进行学习、研究和开发测试。

### 禁止用本项目做什么

- **未经同意克隆他人声音**：包括名人、配音演员、同事和亲友。录音已经公开，不等于可以克隆。
- **冒充和诈骗**：冒充他人骗取财物、信任或信息，或者用来通过声纹、电话等身份核验。
- **造假和损害名誉**：制作虚假新闻、虚假宣传、虚假证据，或者让他人“说出”没说过的话，造成误导或损害名誉。
- **隐瞒 AI 合成**：发布时不按规定标明，或者恶意删除、篡改、隐匿 AI 标识。
- **其他违法用途**：法律法规禁止的任何活动。

### 安全风险

- 生成的语音可能与本人非常相似，足以让人误认。
- 本项目**不会核实**声音是否已获授权，也无法阻止他人滥用。
- 本项目生成的音频**不带任何 AI 标识**，发布时需要自行标明。
- 生成结果可能出现错读、漏读或语气偏差，使用前请自行核对。

### 相关法律规定

以下为中国大陆的主要规定。在其他国家或地区使用，还应遵守当地法律。

| 情形 | 规定 |
| --- | --- |
| 未经同意使用可识别的他人声音 | 可能侵犯声音权益：[《民法典》第一千零一十九条、第一千零二十三条](https://www.court.gov.cn/zixun/xiangqing/233181.html)、[最高人民法院涉人工智能纠纷意见第四条](https://www.court.gov.cn/zixun/xiangqing/511101.html)、[AI 声音侵权案例](https://www.court.gov.cn/zixun/xiangqing/467631.html) |
| 教唆、帮助他人侵权 | 应依法承担侵权责任：[《民法典》第一千一百六十九条](https://www.court.gov.cn/zixun/xiangqing/233181.html) |
| 用克隆声音诈骗 | 可能构成诈骗罪：[《刑法》第二百六十六条](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/bgt/art/2025/art_890f1333b6284c3cbb225c3cd2647c4b.html) |
| 明知他人利用信息网络犯罪，仍提供技术支持等帮助，情节严重 | 可能构成帮助信息网络犯罪活动罪：[《刑法》第二百八十七条之二](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/bgt/art/2025/art_890f1333b6284c3cbb225c3cd2647c4b.html) |
| 通过网络平台发布合成语音 | 应主动声明，并使用平台提供的标识功能：[《人工智能生成合成内容标识办法》第十条](https://www.cac.gov.cn/2025-03/14/c_1743654684782215.htm) |
| 用本项目对外提供互联网服务 | 应履行服务提供者义务，包括提示使用者依法告知声音本人并取得其单独同意：[《互联网信息服务深度合成管理规定》第二条、第十四条](https://www.cac.gov.cn/2022-12/11/c_1672221949354811.htm) |

### 免责声明

- **使用者自行负责**：使用者应自行取得授权，并对所提供的音频，以及生成语音的使用和传播依法承担责任。
- **作者不参与使用**：本项目免费开源，作者不提供在线服务，不收集录音或生成内容，不参与也无法控制他人如何使用，并且不为违法用途提供安装、定制或技术支持。
- **侵权责任**：作者已在上文公开说明本项目的功能和安全风险。他人违反本声明使用本项目，造成侵权、损失或其他法律后果的，在法律允许的范围内，由行为人承担责任，作者不承担责任。参见[最高人民法院涉人工智能纠纷意见第十三条](https://www.court.gov.cn/zixun/xiangqing/511101.html)，具体由人民法院依法认定。
- **按现状提供**：本软件不附带任何担保，担保免责与责任限制见 [GPL-3.0 第 15 至 17 节](../../LICENSE)。
- **适用限度**：本声明不免除依法不得免除的责任（参见[《民法典》第五百零六条](https://www.court.gov.cn/zixun/xiangqing/233181.html)）。本声明是使用要求和法律提示，不改变 GPL-3.0 授予的权利，也不构成法律意见。

## 项目简介

在 Apple 芯片的 Mac 上录一小段自己的声音，就能用它朗读您输入的文字。录音、降噪和语音生成都在本机完成。

[![许可证：GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue)](../../LICENSE)
![平台：Apple 芯片的 Mac](https://img.shields.io/badge/platform-Apple%20silicon%20Mac-lightgrey)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)

[快速开始](#快速开始) · [命令行](#命令行) · [配置和接口](reference-cn.md)

![生成语音页面：两个可选的示例声音、文字输入框、语气和语速选项，以及生成语音按钮](../images/readme/generate.png)

*选择保存好的声音，输入文字，按需选择语气和语速，生成语音。图中的声音名称是演示数据，网页界面为中文。*

## 主要功能

- **本机处理**：录音由 `127.0.0.1` 上的服务处理，只有安装依赖和下载模型时需要联网。
- **网页三步完成**：录音或上传音频，试听并保存，然后生成语音。
- **降噪可对比**：减少背景杂音，减弱咳嗽和喘息，再从原录音和降噪版中选一版。
- **两种声音效果**：可在“原声还原”（更接近原录音）和“音色美化”（声音经过修饰）之间切换。
- **语气和语速可选**：“原声还原”可以选开心、生气、伤心或轻柔的语气，每次生成的强弱会有差别。两种效果都可以在网页上选 0.75 到 2 倍语速。
- **保存一次，重复使用**：两种效果共用保存好的声音。
- **可接入脚本**：降噪、保存声音和生成语音也可以通过命令行和 HTTP 接口使用。

## 快速开始

需要 Apple 芯片的 Mac、Python 3.12、[uv](https://docs.astral.sh/uv/) 和 [ffmpeg](https://ffmpeg.org/)。模型约占 4.3 GB 磁盘空间，Python 依赖另计。

**1. 安装。** 每个服务使用自己的 Python 环境，不会安装到全局。

```bash
git clone <repository-url>
cd mac-voice-clone

for name in cosyvoice qwen3_tts audio_denoise; do
  uv venv --python 3.12 "$name/.venv"
  uv pip install --python "$name/.venv/bin/python" -r "$name/requirements.txt"
done
```

**2. 启动服务。**

```bash
sh scripts/restart_all.sh
```

> **重启会删除生成的音频。** 每次运行都会直接删除 `output/audio/` 下生成的语音、降噪后的录音和测试音频，不会询问，也不进废纸篓。保存的声音会保留。需要的文件请先复制出来。

**3. 打开 <http://127.0.0.1:8010/>**，按页面提示操作。每个模型在第一次使用时从 ModelScope 下载，所以首次运行需要等待较久。

![录音页面：一段供朗读的文字和开始录音按钮](../images/readme/record.png)

*第 1 步：朗读页面上的文字，或上传内容相同的录音。*

需要停止全部服务时，运行 `sh scripts/stop_all.sh`。只想删除生成的音频、不重启服务时，运行 `sh scripts/clean_cache.sh`。

## 命令行

在仓库根目录运行。建议使用 5 到 10 秒的清晰录音。

```bash
# 1. 降噪（可选）
sh audio_denoise/scripts/denoise.sh sample.wav clean.wav

# 2. 保存声音，并填写录音里说的原文
sh cosyvoice/scripts/register_voice.sh my_voice clean.wav "录音里说的文字"

# 3. 生成语音
sh cosyvoice/scripts/synthesize.sh my_voice "要朗读的文字" result.wav

# 指定语气和语速；只调语速时，语气填 ""
sh cosyvoice/scripts/synthesize.sh my_voice "要朗读的文字" result.wav "请非常开心地说一句话。" 1.25
```

用同一个名称再次保存，会替换原来的声音。以上命令使用“原声还原”；要用“音色美化”，把 `cosyvoice/` 换成 `qwen3_tts/`。“音色美化”没有语气选项：它的 `synthesize.sh` 第四个参数是语言，例如 `auto`，第五个是语速。

## 工作方式

```mermaid
flowchart LR
  A[录音或上传音频] --> B["降噪（可选）<br/>端口 8012"]
  A --> C[保存的声音]
  B --> C
  C --> D["原声还原<br/>端口 8010"]
  C --> E["音色美化<br/>端口 8011"]
  D --> F[WAV 文件]
  E --> F
```

| 目录 | 作用 | 模型 |
| --- | --- | --- |
| `cosyvoice/` | 网页界面和“原声还原” | CosyVoice 3（0.5B，8 位） |
| `qwen3_tts/` | “音色美化” | Qwen3-TTS（0.6B，8 位） |
| `audio_denoise/` | 录音降噪 | MossFormer2（48 kHz） |
| `scripts/` | 启动和停止全部服务，删除生成的音频 | |
| `output/` | 保存的声音、生成的语音和日志，不进 Git | |

端口、模型、保存位置和 HTTP 接口见[配置和接口](reference-cn.md)。

## 常见问题

- **服务没有启动**：查看 `output/logs/` 里对应的日志。如果端口被占用，请关闭占用它的程序。
- **首次运行很慢**：可能正在下载模型，进度会写入 `output/logs/`。
- **无法使用麦克风**：用 <http://127.0.0.1:8010/> 打开页面，不要直接打开 HTML 文件，并在浏览器中允许使用麦克风。

## 本机部署注意事项

- `output/` 里有真实的人声，不要提交或公开。
- 服务没有登录验证，请保持在 `127.0.0.1`，不要开放到互联网。

## 开发

测试会加载真实模型，请先完成安装：

```bash
cosyvoice/.venv/bin/python cosyvoice/test/test_cosyvoice.py
qwen3_tts/.venv/bin/python qwen3_tts/test/test_qwen3_tts.py
audio_denoise/.venv/bin/python audio_denoise/test/test_denoise.py
```

## 许可证

代码使用 [GPL-3.0](../../LICENSE) 许可证。模型和第三方依赖不包含在本仓库中，遵循各自的许可证。

| 模型 | 用途 | 许可证 |
| --- | --- | --- |
| [Fun-CosyVoice3-0.5B-2512](https://huggingface.co/FunAudioLLM/Fun-CosyVoice3-0.5B-2512) | 原声还原 | Apache-2.0 |
| [Qwen3-TTS-12Hz-0.6B-Base](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base) | 音色美化 | Apache-2.0 |
| [MossFormer2_SE_48K](https://huggingface.co/alibabasglab/MossFormer2_SE_48K) | 录音降噪 | Apache-2.0 |
| [Silero VAD](https://github.com/snakers4/silero-vad) | 人声检测 | MIT |

两个语音模型实际下载的是 MLX 转换版：[Fun-CosyVoice3-0.5B-2512-8bit](https://huggingface.co/mlx-community/Fun-CosyVoice3-0.5B-2512-8bit)（配合 [S3TokenizerV3](https://huggingface.co/mlx-community/S3TokenizerV3)）和 [Qwen3-TTS-12Hz-0.6B-Base-8bit](https://huggingface.co/mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit)。前两个转换版的页面没有注明许可证，表中列出的是原模型的许可证。

## 致谢

- [CosyVoice](https://github.com/QwenAudio/CosyVoice)：语音模型
- [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS)：语音模型
- [ClearerVoice-Studio](https://github.com/modelscope/ClearerVoice-Studio)：录音降噪
- [Silero VAD](https://github.com/snakers4/silero-vad)：人声检测
- [MLX](https://github.com/ml-explore/mlx)、[mlx-audio](https://github.com/Neywa-Labs/mlx-audio)、[mlx-audio-plus](https://github.com/DePasqualeOrg/mlx-audio-plus)：在 Apple 芯片上运行模型
- [FFmpeg](https://ffmpeg.org/)：音频转换和语速调整
