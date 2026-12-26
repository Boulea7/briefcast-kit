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

画面默认标注第一条来源的标题，超过 14 字会截短。逐帧生成 RGB 图像，经管道送给 FFmpeg，不保留整期帧序列。视频编码设为两线程，滤镜和音频编码各一线程。

渲染后用 ffprobe 扫描媒体包，核对编码、分辨率、帧率、帧数、音频采样率和声道、起点、时长及章节标题和边界。时间容差为 1 毫秒。此检查不逐帧解码，也无法发现缺字、误读或错误数据。发布前请人工查看封面、字幕、来源与章节切换，并试听有声版本。单元测试模拟编码与探测结果，可用以下命令运行。

```sh
python -B -m unittest discover -s tests -p 'test_render.py'
```
