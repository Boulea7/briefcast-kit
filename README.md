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
.venv/bin/python -m briefcast segments examples/hardware.json --out run/segments
.venv/bin/python -m briefcast feishu examples/hardware.json --out run/feishu
.venv/bin/python -m briefcast feed examples/hardware.json --out run/feed --published 2026-01-02T12:00:00+08:00 --approve
```

`feishu` creates a local dry-run by default. Sending requires an explicit option and a configured sender. `--engine silent` checks layout and motion without a voice track. `--portrait` makes a narrow-screen version.

Dates must precede publication. Missing sources, conflicting conditions, and unverified numbers fail the check. Examples are fictional practice data.

The repository contains no accounts, cookies, tokens, private media, or protected external audio.
