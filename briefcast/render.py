"""Stream one RGB card at a time to FFmpeg and verify the muxed issue."""

import json
import re
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path

from . import speech

FILES = ("sound.wav", "captions.srt", "timeline.json", "cover.png", "video.mp4")


def _metadata(chapters):
    lines = [";FFMETADATA1"]
    for chapter in chapters:
        title = re.sub(r"([\\=#;])", r"\\\1", chapter["title"])
        if "\n" in title or "\r" in title:
            raise ValueError("章节标题不能换行")
        lines.extend(["[CHAPTER]", f"TIMEBASE=1/{speech.FPS}",
                      f"START={chapter['start']}", f"END={chapter['end']}", f"title={title}"])
    return "\n".join(lines) + "\n"


def _frames(draw, timeline):
    for cue in timeline["cues"]:
        story = cue["story"]
        span = timeline["spans"][story]
        length = span["end"] - span["start"]
        for frame in range(cue["start"], cue["end"]):
            yield draw(story, frame - span["start"], length, cue["text"]).tobytes()


def _evidence_bindings(issue, timeline):
    """Attach auditable evidence records to each narrated cue.

    Missing media is represented explicitly with null asset/frame values and
    status ``missing``. The renderer never invents a file or frame range.
    """
    stories = issue["stories"]
    result = []
    per_story = {}
    for index, story in enumerate(stories):
        records = story.get("evidence", [])
        if records:
            per_story[index] = [dict(record) for record in records]
        else:
            per_story[index] = [{"evidence_id": f"source:{source.get('id', source_index)}",
                                 "asset_id": None, "frame_range": None}
                                for source_index, source in enumerate(story["sources"], 1)]
    cue_numbers = {}
    for cue in timeline["cues"]:
        story_index = cue["story"]
        number = cue_numbers.get(story_index, 0) + 1
        cue_numbers[story_index] = number
        sentence_id = f"{stories[story_index].get('id', story_index)}:cue-{number}"
        for record in per_story[story_index]:
            result.append({"evidence_id": record["evidence_id"],
                           "sentence_id": sentence_id,
                           "asset_id": record["asset_id"],
                           "frame_range": record["frame_range"],
                           "status": "bound" if record["asset_id"] is not None else "missing",
                           "cue_start": cue["start"], "cue_end": cue["end"]})
    return result


def _encode(work, size, frames):
    cmd = [
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-filter_threads", "1",
        "-threads", "1", "-f", "rawvideo", "-pixel_format", "rgb24",
        "-video_size", f"{size[0]}x{size[1]}", "-framerate", str(speech.FPS), "-i", "pipe:0",
        "-threads", "1", "-i", "sound.wav", "-f", "ffmetadata", "-i", "chapters.txt",
        "-map", "0:v:0", "-map", "1:a:0", "-map_chapters", "2",
        "-c:v", "libx264", "-threads:v", "2", "-preset", "veryfast", "-crf", "18",
        "-pix_fmt", "yuv420p", "-force_key_frames", "chapters",
        "-c:a", "aac", "-threads:a", "1", "-b:a", "128k", "-movflags", "+faststart",
        "video.mp4",
    ]
    with tempfile.TemporaryFile(dir=work) as log:
        with subprocess.Popen(cmd, cwd=work, stdin=subprocess.PIPE, stderr=log) as process:
            broken = False
            try:
                with process.stdin as stream:
                    for frame in frames:
                        stream.write(frame)
            except BrokenPipeError:
                broken = True
            except BaseException:
                process.kill()
                raise
            try:
                code = process.wait(timeout=120)
            except subprocess.TimeoutExpired as exc:
                process.kill()
                raise ValueError("FFmpeg 写入 MP4 超时") from exc
            if broken or code or log.tell():
                log.seek(max(0, log.tell() - 2048))
                detail = log.read().decode("utf-8", "replace").strip()
                raise ValueError(f"FFmpeg 编码失败 ({code}) {detail}")


def _verify(report, size, timeline):
    """Check packet totals without decoding a second copy of the video."""
    frames = timeline["frames"]
    duration = Fraction(frames, speech.FPS)
    try:
        video, = [s for s in report["streams"] if s["codec_type"] == "video"]
        audio, = [s for s in report["streams"] if s["codec_type"] == "audio"]
        if (video["codec_name"] != "h264" or video["pix_fmt"] != "yuv420p"
                or (video["width"], video["height"]) != size
                or Fraction(video["avg_frame_rate"]) != speech.FPS
                or int(video["nb_frames"]) != frames
                or int(video["nb_read_packets"]) != frames):
            raise ValueError("视频格式或帧数不符")
        if (audio["codec_name"] != "aac" or int(audio["sample_rate"]) != speech.RATE
                or audio["channels"] != 1 or int(audio["nb_read_packets"]) <= 0
                or int(audio["nb_read_packets"]) != int(audio["nb_frames"])):
            raise ValueError("音频格式或包数不符")
        for track in (video, audio):
            if (Fraction(track["start_time"]) != 0
                    or abs(Fraction(track["duration"]) - duration) > Fraction(1, 1000)):
                raise ValueError("音视频时间轴不符")
        if abs(Fraction(report["format"]["duration"]) - duration) > Fraction(1, 1000):
            raise ValueError("容器时长不符")
        for actual, expected in zip(report["chapters"], timeline["chapters"], strict=True):
            if actual["tags"]["title"] != expected["title"]:
                raise ValueError("章节标题不符")
            for edge in ("start", "end"):
                target = Fraction(expected[edge], speech.FPS)
                if abs(Fraction(actual[edge + "_time"]) - target) > Fraction(1, 1000):
                    raise ValueError("章节边界不符")
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
        raise ValueError(f"ffprobe 校验失败，{exc}") from exc


def _probe(work, size, timeline):
    try:
        result = subprocess.run([
            "ffprobe", "-v", "error", "-threads", "1", "-count_packets",
            "-show_streams", "-show_format", "-show_chapters", "-of", "json", "video.mp4",
        ], cwd=work, capture_output=True, timeout=120)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("ffprobe 校验超时") from exc
    if result.returncode or result.stderr:
        detail = result.stderr[-2048:].decode("utf-8", "replace").strip()
        raise ValueError(f"ffprobe 读取失败 ({result.returncode}) {detail}")
    _verify(json.loads(result.stdout), size, timeline)


def render(issue: dict, directory: Path, *, engine="silent", voice="Tingting",
           audio_dir=None, font=None, portrait=False) -> dict:
    """Render a validated issue. Publish the MP4 last, after probing."""
    from functools import partial
    from .design import draw

    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        dest = directory / name
        if dest.exists() or dest.is_symlink():
            raise FileExistsError(f"已有 {name}，请使用新的输出目录")
    size = (1080, 1920) if portrait else (1920, 1080)
    stories = []
    for story in issue["stories"]:
        source = story["sources"][0]["title"]
        credit = source if len(source) <= 14 else source[:13] + "…"
        stories.append({"caption_source": credit, **story})
    draw_plate = partial(draw, dict(issue, stories=stories, audio=engine),
                   font=font, portrait=portrait)
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        work = Path(tmp)
        timeline = speech.narrate(issue, work, engine=engine,
                                  voice=voice if engine == "say" else None,
                                  audio_dir=audio_dir)
        chapters = [dict(span, title=stories[span["story"]]["title"])
                    for span in timeline["spans"]]
        timeline["chapters"] = chapters
        plans = []
        for i, story in enumerate(stories):
            marks = []
            if story.get("visual", {}).get("focus") is not None:
                from . import motion
                cues = [cue for cue in timeline["cues"] if cue["story"] == i]
                marks = motion.plan(story, cues, start=chapters[i]["start"])
            plans.append(marks)
        timeline["focus"] = plans
        timeline["evidence_bindings"] = _evidence_bindings(issue, timeline)

        def card(index, frame, duration, caption):
            image = draw_plate(index, frame, duration, caption)
            if plans[index]:
                visual = stories[index]["visual"]
                motion.overlay(image, portrait=portrait, desk=issue["desk"],
                               kind=visual["kind"], count=len(visual["items"]),
                               frame=frame, duration=duration, plan=plans[index])
            return image

        (work / "chapters.txt").write_text(_metadata(chapters), encoding="utf-8")
        (work / "timeline.json").write_text(
            json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        length = chapters[0]["end"]
        card(0, length - 1, length, issue["title"]).save(work / "cover.png")
        _encode(work, size, _frames(card, timeline))
        _probe(work, size, timeline)
        for name in FILES:
            (work / name).replace(directory / name)
    return {"fps": speech.FPS, "frames": timeline["frames"], "engine": engine,
            "duration": timeline["frames"] / speech.FPS, "width": size[0], "height": size[1],
            "chapters": len(chapters), "files": list(FILES)}
