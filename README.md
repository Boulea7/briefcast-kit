# briefcast-kit

Generate captions, narrated or silent videos, Feishu card previews, and local feeds from evidence-linked scripts.

## Quick start

Requires Python 3.11 or newer and Pillow 10 or newer.

```sh
uv venv .venv
uv pip install --python .venv/bin/python Pillow
.venv/bin/python -m unittest discover -s tests
.venv/bin/python -m briefcast check examples/hardware.json
.venv/bin/python -m briefcast render examples/hardware.json --out run/film --engine silent
# macOS system TTS, when available
.venv/bin/python -m briefcast render examples/hardware.json --out run/film-say --engine say --voice Tingting
.venv/bin/python -m briefcast segments examples/hardware.json --out run/segments
.venv/bin/python -m briefcast feishu examples/hardware.json --out run/feishu
.venv/bin/python -m briefcast feed examples/hardware.json --out run/feed --published 2026-01-02T12:00:00+08:00 --approve
```

`feishu` creates a local dry-run by default. Sending requires an explicit option and a configured sender. `--engine silent` checks layout and motion without a voice track. `--portrait` makes a narrow-screen version.

`--engine say` uses the local macOS speech service and keeps the generated WAV, AAC track, subtitles, and timeline in the output directory. Voice names are machine-specific. `--engine clips` accepts pre-recorded clips from `--audio-dir`.

Dates must precede publication. Missing sources, conflicting conditions, and unverified numbers fail the check. Examples are fictional practice data.

The repository contains no accounts, cookies, tokens, private media, or protected external audio.


## 每日行情

[趋势表示例](examples/trend.json)支持按口播逐行高亮、并排显示前后两天的数值与日变化。缺报断线，不推算价格。见[横竖屏渲染方法](docs/visuals.md#每日对照表)。

## 逐句核验

已有 newswire-kit 核稿包的编辑可直接按[跨仓库交稿流程](docs/handoff.md)操作。给模型的输入只留必要段落。原始网址、时间和证据编号在本地回填，逐句显示数字和单位风险，复核后生成可渲染稿。

见[渲染与证据绑定](docs/render.md)。把已核过的来源编号、本地素材摘要和字幕文本绑定到同一句。成片时间线会分别记录源帧与播出帧。来源文字独占一行，未实际入画的材料不计入画面覆盖。可从 [newswire-kit](https://github.com/Boulea7/newswire-kit) 的本地核稿包开始，示例均使用合成数据。
