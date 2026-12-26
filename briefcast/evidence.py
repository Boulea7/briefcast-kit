"""Show a verified local still for one explicit caption. Never fetch source URLs."""

import hashlib
import io
import subprocess
import tempfile
from pathlib import Path


def bindings(issue, timeline):
    """One row per cue. Neither a citation nor a declared asset proves it was shown."""
    numbers = {}
    rows = []
    for cue in timeline["cues"]:
        i = cue["story"]
        story = issue["stories"][i]
        number = numbers[i] = numbers.get(i, 0) + 1
        row = dict(sentence_id=f"{story.get('id', i)}:cue-{number}",
                   cue_start=cue["start"], cue_end=cue["end"], status="missing",
                   evidence_id=None, source_id=None, asset_id=None, frame_range=None,
                   source_range=None, display_range=None)
        for record in story.get("evidence", ()):
            if record.get("cue") == number:
                if (record["caption"] != cue["text"] or row["status"] != "missing"
                        or not 0 <= cue["start"] < cue["end"] <= timeline["frames"]):
                    raise ValueError("证据与成片字幕或帧区间不匹配")
                row.update(record, status="pending")
        rows.append(row)
    if sum(r["status"] == "pending" for r in rows) != sum(
            "cue" in r for s in issue["stories"] for r in s.get("evidence", ())):
        raise ValueError("找不到绑定的字幕")
    return rows


def _video_still(path, frame):
    # Decode a single visual frame in presentation order. No audio or URL inputs.
    try:
        result = subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-filter_threads", "1",
            "-threads", "1", "-protocol_whitelist", "file", "-f", "mov", "-max_pixels", "16777216",
            "-i", str(path), "-map", "0:V:0", "-an", "-sn", "-dn",
            "-vf", f"select=eq(n\\,{frame}),scale=1920:1920:force_original_aspect_ratio=decrease",
            "-frames:v", "1", "-threads", "1", "-c:v", "png", "-f", "image2pipe", "pipe:1",
        ], capture_output=True, timeout=30)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("证据取帧超时") from exc
    if result.returncode or not result.stdout:
        raise ValueError("源视频无效或取帧越界")
    return result.stdout


def still(record, media_dir, size):
    from PIL import Image, ImageOps

    if media_dir is None:
        raise ValueError("分句证据需要 --media-dir")
    path = Path(media_dir) / record["asset_id"]
    if path.is_symlink() or not path.is_file() or path.parent.resolve() != Path(media_dir).resolve():
        raise ValueError("证据素材缺失或路径无效")
    if path.stat().st_size > 128 * 1024**2:
        raise ValueError("单个证据文件不能超过 128 MiB")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != record["sha256"]:
        raise ValueError("证据文件摘要不符")
    if path.suffix == ".mp4":
        # Decode the very bytes we just hashed, including non-faststart files.
        with tempfile.TemporaryDirectory() as folder:
            clip = Path(folder) / "source.mp4"
            clip.write_bytes(data)
            data = _video_still(clip, record["source_range"][0])
    with Image.open(io.BytesIO(data), formats=["PNG"]) as im:
        if im.width * im.height > 16777216 or im.is_animated:
            raise ValueError("证据图片过大或包含多帧")
        rgba = im.convert("RGBA")
        if rgba.getchannel("A").getextrema()[0] != 255:
            raise ValueError("证据图片需为不透明截图")
        return ImageOps.contain(rgba.convert("RGB"), size, Image.Resampling.LANCZOS)
