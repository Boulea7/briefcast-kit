"""Frame-aligned narration, subtitles and story spans."""

import re
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

FPS = 30
RATE = 48000
SAMPLES = RATE // FPS
MAX_CHARS = 20
MAX_FRAMES = 30 * FPS
SENTENCE = "。！？!?；;."
CLAUSE = "，,：:、"
CLOSE = "）】》」’”)]"
# Keep model names, decimal numbers, ranges and familiar units together.
TOKEN = re.compile(
    r"(?:[￥¥$+−-]?\d+(?:[.,:/~–-]\d+)*(?: *[万亿千百]+)?(?: *"
    r"(?:人民币|美元|元|毫秒|分钟|小时|秒|瓦|度|克|公斤|厘米|毫米|英寸|人|台|件|折|年|月|日|倍|[%％℃]|[a-zA-Z]+(?:/[a-zA-Z]+)?))?)"
    r"|(?:[A-Za-z][A-Za-z0-9]*(?:[-_./+][A-Za-z0-9]+)*(?: [A-Za-z]*\d+(?:[.-]\d+)*[A-Za-z]*)?(?: (?:Pro|Max|Ultra|Plus|Mini|Ti))*)"
    r"|(?:[零一二三四五六七八九十百千万亿两点]+(?:美元|元|小时|分钟|秒|台|件|折|倍|克|瓦|年|月|日))"
    r"|(?:如果|只有|仅限|至少|不含|不超过|前提是|除非|才会|否则|但是|同时|仍需)"
)


def _protected_breaks(text: str, *, speech_limit=False) -> set[int]:
    """Positions inside a token, shared by narration and on-screen line wrapping."""
    protected = set()
    for token in TOKEN.finditer(text):
        if speech_limit and len(token.group()) > MAX_CHARS:
            raise ValueError("单个型号或数字超过 20 字，请改写口播")
        protected.update(range(token.start() + 1, token.end()))
    return protected


def _split(text: str) -> list[str]:
    text = " ".join(text.split())
    if not text:
        raise ValueError("口播不能为空")
    protected = _protected_breaks(text, speech_limit=True)

    # Minimize awkward breaks over the entire story, avoiding tiny orphan tails.
    best = {len(text): (0, [])}
    for i in reversed(range(len(text))):
        if i in protected or text[i].isspace() or text[i] in SENTENCE + CLAUSE + CLOSE:
            continue
        for j in range(i + 1, min(len(text), i + MAX_CHARS) + 1):
            if j in protected or text[j - 1] in " （【《「‘“([":
                continue
            k = j + int(text[j:j + 1] == " ")
            if k not in best:
                continue
            line = text[i:j]
            last = line.rstrip(CLOSE)[-1]
            cost = best[k][0] + 8 + max(0, 6 - len(line)) ** 2
            if k < len(text) and last not in SENTENCE:
                if last in CLAUSE:
                    cost += 6
                elif k > j or text.startswith(("如果", "仅限", "但是", "除非", "否则", "还要", "为了", "同时", "只有", "才能", "因为", "所以"), k):
                    cost += 16
                else:
                    cost += 34
            cost += 28 * sum(c in "。！？!?；;" for c in line.rstrip(CLOSE)[:-1])
            cost += (len(line) - 13) ** 2 / 24
            if i not in best or cost < best[i][0]:
                best[i] = cost, [line, *best[k][1]]
    if 0 not in best:
        raise ValueError("无法按 20 字断句，请缩短型号或检查标点")
    return best[0][1]


def segments(issue: dict) -> list[dict]:
    return [{"story": i, "text": line}
            for i, story in enumerate(issue["stories"])
            for line in _split(story["spoken"])]


def _run(args: list[str], data: bytes = b"") -> bytes:
    try:
        return subprocess.run(args, input=data, capture_output=True, check=True, timeout=45).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"{args[0]} 执行失败，请检查本地安装、发音人或音频格式") from exc


def _voice(requested: str | None) -> str:
    if sys.platform != "darwin":
        raise ValueError("say 仅支持 macOS")
    listing = _run(["/usr/bin/say", "-v", "?"]).decode("utf-8")
    voices = re.findall(r"^(.+?)\s+zh_(?:CN|TW|HK)\s+#", listing, re.M)
    if requested is None:
        candidates = re.findall(r"^(.+?)\s+zh_CN\s+#", listing, re.M)
        candidates.sort(key=lambda name: not name.startswith("Tingting"))
    else:
        candidates = [name for name in voices if name == requested or name.startswith(requested + " (")]
    if not candidates or (requested is not None and len(set(candidates)) != 1):
        raise ValueError("请从 say -v '?' 选择唯一、已安装的中文发音人")
    return candidates[0]


def _pcm(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"需要本地 WAV 文件 {path.name}")
    try:
        with wave.open(str(path), "rb") as stream:
            channels, width, rate, count, *_ = stream.getparams()
            if channels not in (1, 2) or width != 2 or not 8000 <= rate <= 96000:
                raise ValueError(f"{path.name} 需要 8–96 kHz 单声道或双声道 PCM16 WAV")
            if not 0 < count <= 30 * rate:
                raise ValueError(f"{path.name} 为空或超过 30 秒")
            raw = stream.readframes(count)
            if len(raw) != count * channels * width:
                raise ValueError(f"{path.name} 音频不完整")
    except (wave.Error, EOFError, struct.error) as exc:
        raise ValueError(f"{path.name} 不是有效的 PCM WAV") from exc
    if channels != 1 or rate != RATE:
        raw = _run([
            "ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file",
            "-threads", "1", "-filter_threads", "1", "-f", "wav", "-i", str(path.absolute()),
            "-threads", "1", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "pipe:1",
        ])
    if len(raw) < 6:
        raise ValueError(f"{path.name} 无可用采样")
    # Apply a five millisecond ramp only at the two edges.
    samples = bytearray(raw)
    fade = min(RATE // 200, len(raw) // 4)
    for i in range(fade):
        for offset in (2 * i, len(raw) - 2 * (i + 1)):
            value = struct.unpack_from("<h", raw, offset)[0]
            struct.pack_into("<h", samples, offset, round(value * i / fade))
    return bytes(samples)


def _stamp(frame: int) -> str:
    seconds, ms = divmod(round(frame * 1000 / FPS), 1000)
    minutes, sec = divmod(seconds, 60)
    hours, minute = divmod(minutes, 60)
    return f"{hours:02}:{minute:02}:{sec:02},{ms:03}"


def narrate(issue: dict, directory: Path, *, engine: str = "silent",
            voice: str | None = None, audio_dir: Path | None = None) -> dict:
    if engine not in ("silent", "say", "clips"):
        raise ValueError("engine 仅支持 silent、say 或 clips")
    if (engine == "clips") != (audio_dir is not None):
        raise ValueError("仅 clips 模式需要指定 audio_dir")
    if voice is not None and engine != "say":
        raise ValueError("仅 say 模式可指定 voice")
    lines = segments(issue)
    if not lines:
        raise ValueError("缺少口播")
    if engine == "say":
        if any("[[" in line["text"] for line in lines):
            raise ValueError("口播不能包含 say 控制指令")
        voice = _voice(voice)
    directory.mkdir(parents=True, exist_ok=True)
    cues, spans, subtitles = [], [], []
    frame = 0
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        work = Path(tmp).absolute()
        with wave.open(str(work / "sound.wav"), "wb") as track:
            track.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            for n, line in enumerate(lines, 1):
                text, story = line["text"], line["story"]
                final = n == len(lines) or lines[n]["story"] != story
                pause = 12 if final else 6 if text.rstrip(CLOSE)[-1] in SENTENCE else 3
                if engine == "silent":
                    raw = b""
                    duration = max(FPS, 7 * len(text)) + pause
                else:
                    if engine == "say":
                        path = work / f"{n:03}.wav"
                        _run(["/usr/bin/say", "-v", voice, "-o", str(path),
                              "--data-format=LEI16@48000", "-f", "-"], text.encode("utf-8"))
                    else:
                        path = audio_dir / f"{n:03}.wav"
                    raw = _pcm(path)
                    duration = (len(raw) // 2 + SAMPLES - 1) // SAMPLES + pause
                end = frame + duration
                if duration > MAX_FRAMES or end > 900 * FPS:
                    raise ValueError("含停顿单句不能超过 30 秒，整期不能超过 15 分钟")
                track.writeframesraw(raw)
                track.writeframesraw(bytes(2 * duration * SAMPLES - len(raw)))
                cues.append(dict(line, start=frame, speech_end=end-pause, end=end))
                if not spans or spans[-1]["story"] != story:
                    spans.append({"story": story, "start": frame})
                spans[-1]["end"] = end
                subtitles.append(f"{n}\n{_stamp(frame)} --> {_stamp(end)}\n{text}\n\n")
                frame = end
        (work / "captions.srt").write_text("".join(subtitles), encoding="utf-8")
        for name in ("sound.wav", "captions.srt"):
            (work / name).replace(directory / name)
    return {"fps": FPS, "frames": frame, "cues": cues, "spans": spans, "engine": engine}
