# 口播与字幕

下面使用虚构的装机算例。在项目根目录运行，先按默认静音模式审片，再导出分句清单。各次渲染用独立的输出目录。

```sh
python -m briefcast render examples/hardware.json --out run/preview
python -m briefcast segments examples/hardware.json --out run/segments.json
```

每条字幕最多 20 个字符，英文、标点、句内空格都计入。分句会合并连续空白，优先在句末和逗号处切分，并保护常见数字、单位和英文型号。中文品牌和少见单位仍可能拆开。录音前请复核条件、数字和读法，必要时给原稿加标点，重新导出。过长的单个型号会报错。

## 导入逐句录音

按清单顺序，每句保存一个文件，从 `my-voice/001.wav` 开始，跨故事连续编号。改稿后先复查编号。只用有权使用的语音，去掉多余的头尾空白。输入为 PCM16 WAV，8–96 kHz，单声道或双声道。优先用 48 kHz 单声道，其他规格需要系统 FFmpeg。缺文件或格式不符会中止。

```sh
python -m briefcast render examples/hardware.json --out run/recorded --engine clips --audio-dir my-voice
```

## macOS 系统语音

先查看已安装的发音人。仅在列表中有对应中文发音人时使用下方示例。同名时请用引号传入完整名称。省略 `--voice` 时优先选 Tingting，再选列表中首个中国大陆中文发音人。没有可选项时会报错。程序只写文件，不播放、不安装语音。

```sh
say -v '?'
python -m briefcast render examples/hardware.json --out run/clip --engine say --voice Tingting
```

## 对齐与验收

`sound.wav` 为 48 kHz 单声道 PCM16，每帧 1,600 个采样，`captions.srt` 用 UTF-8。时间轴按 30 fps 记录，故事从 0 编号，起始帧包含在内，结束帧不包含在内。静音审片每字估 7 帧，至少 1 秒。有声模式按实际采样数向上取整，首尾各约 5 毫秒淡入淡出。短停顿、句末和故事末分别留 3、6、12 帧，字幕保留至停顿结束。含停顿每句最多 30 秒，整期最多 15 分钟。

```sh
python -B -m unittest discover -s tests -p 'test_speech.py'
```

离线测试用合成采样核对时长、尾部补零、淡入淡出和字幕边界。双声道重采样测试需要 FFmpeg。单测模拟系统语音命令，另在 macOS 用本机 Tingting 实测过一句虚构算例的文件输出。未试听，未验证其他平台的发音人。
