# 本地渲染

安装 Pillow 10 或更高版本、中文字体，以及带 libx264 和 AAC 编码器的 FFmpeg。确保命令行能找到 `ffmpeg` 和 `ffprobe`。示例采用虚构算例，默认静音。

```sh
python -m briefcast render examples/hardware.json --out run/landscape
python -m briefcast render examples/hardware.json --portrait --out run/portrait
```

横版 1920×1080，竖版 1080×1920。可用 `--font` 指定本地字体文件。macOS 系统语音和逐句 WAV 导入见[口播与字幕](narration.md)，图形与排字见[画面说明](visuals.md)。

每次使用独立的输出目录。已存在同名产物时会中止。渲染时在目录内暂存音视频，完成校验后依次移入以下文件，最后移入 MP4。不要并发写入同一目录。

| 文件 | 内容 |
| --- | --- |
| sound.wav | 48 kHz 单声道 PCM16，静音审片也有音轨 |
| captions.srt | UTF-8 可编辑字幕，按帧边界折算到最近毫秒 |
| timeline.json | 帧率、总帧数、配音方式、字幕、故事区间和章节 |
| cover.png | 第一条新闻的完整图形，底栏显示节目名 |
| video.mp4 | 30 fps H.264、AAC，画面含字幕，每条新闻一个内嵌章节 |

`timeline.json` 中的 `cues`、`spans` 和 `chapters` 共用从零开始的相对帧号，与时区和播报日期无关。`story` 为从零开始的新闻序号。每个区间包含 `start`，到 `end` 前一帧为止。第 30 帧在第 1 秒开始。MP4 章节按毫秒存储，部分播放器不显示章节。

画面默认标注第一条来源的标题，过长时按可用宽度截短。展示证据原图时使用对应的来源。逐帧生成 RGB 图像，经管道送给 FFmpeg，不保留整期帧序列。视频编码设为两线程，滤镜和音频编码各一线程。

渲染后用 ffprobe 扫描媒体包，核对编码、分辨率、帧率、帧数、音频采样率和声道、起点、时长及章节标题和边界。时间容差为 1 毫秒。此检查不逐帧解码，也无法发现缺字、误读或错误数据。发布前请人工查看封面、字幕、来源与章节切换，并试听有声版本。单元测试模拟编码与探测结果，可用以下命令运行。

```sh
python -B -m unittest discover -s tests -p 'test_render.py'
```

## 逐句展示本地证据

先用 `segments` 确认分句。下面的离线算例只给第一条新闻的第三句配一张自制截图，供检查合成效果。换成实际资料时，只使用允许公开展示且已隐去个人信息的文件。每次运行换一个空目录。

```sh
python -m briefcast segments examples/ai.json --out run/cues.json
python - <<'PY'
from hashlib import sha256
from pathlib import Path
import json
from PIL import Image, ImageDraw

doc = json.loads(Path("examples/ai.json").read_text(encoding="utf-8"))
cues = json.loads(Path("run/cues.json").read_text(encoding="utf-8"))
card = Image.new("RGB", (800, 300), "#F9F6ED")
ImageDraw.Draw(card).text((60, 96), "DEMO   /   MOBILE: PENDING", fill="#202322", font_size=44)
path = Path("run/demo.png")
card.save(path)
doc["stories"][0]["evidence"] = [{
    "evidence_id": "mobile-preview", "source_id": "sample-quota",
    "cue": 3, "caption": cues[2]["text"], "asset_id": path.name,
    "sha256": sha256(path.read_bytes()).hexdigest(), "source_range": [0, 1]
}]
Path("run/issue.json").write_text(json.dumps(doc), encoding="utf-8")
PY
python -m briefcast check run/issue.json
python -m briefcast render run/issue.json --media-dir run --out run/evidence
```

- `cue` 在每条新闻内从 1 编号，`caption` 与对应字幕完全一致。每句最多展示一份材料。`source_id` 须在这条新闻的 `sources` 中。改口播后重新核对编号和原句。
- `asset_id` 为素材目录下的文件名，例如 `demo.png` 或 `review.mp4`，上限 128 MiB。仅接受不透明的单帧 PNG 或本地 MP4。检查稿件时核对字段，渲染时核对本地文件、SHA-256 和解码。缺文件、摘要变化、帧号越界会中止。
- `source_range` 属于源文件，按解码后的显示顺序从零计帧，当前只取一帧定格。PNG 填 `[0,1]`，取源视频第 120 帧填 `[120,121]`。不引入原音轨。该帧等比缩放，替换本句图表与强调标记，保留标题、来源和字幕。
- `display_range` 属于成片，自动取这一句含尾停顿的 `[start,end)`。例如源帧 `[120,121)` 可以在成片 `[268,329)` 展示。数字无需相交。每句结束后恢复图表或展示下一句独立指定的证据。

### 从旧稿迁移

旧的 `evidence_id / asset_id / frame_range` 三字段仍可读取，按新闻归入 `timeline.json` 的 `unassigned_evidence`。原声明缺少明确的字幕和原文件摘要，不能自动推算成片位置。按上例逐条改写并重新渲染。复核历史覆盖率时，只统计 `evidence_version == 2` 的时间线。

新版 `evidence_bindings` 每句恰好一行。只放来源文字或未指定素材的句子记为 `missing`。图像实际送入编码器且完整写完该句，并通过整片媒体校验后，最终时间线才会出现 `bound`。命令返回 `bound_cues` 和 `total_cues`。这两个数字衡量画面展示，来源真实性、文字清晰度和截图能否支持口播仍需编辑逐条审查。
