"""Map editorial phrases to local frame offsets and annotate chart margins."""


def _compact(text):
    return "".join(text.split())


def _anchors(story):
    visual = story["visual"]
    if "focus" not in visual:
        return []
    focus = visual["focus"]
    if not isinstance(focus, list) or len(focus) != len(visual["items"]):
        raise ValueError("visual.focus 应为与 items 一一对应的数组")
    spoken = _compact(story["spoken"])
    anchors = []
    for item, phrase in enumerate(focus):
        if phrase is None:
            continue
        key = f"visual.focus[{item}]"
        if not isinstance(phrase, str) or not (needle := _compact(phrase)):
            raise ValueError(f"{key} 应为非空短语或 null")
        pos = spoken.find(needle)
        if pos < 0 or spoken.find(needle, pos + 1) >= 0:
            raise ValueError(f"{key} 必须在口播中恰好出现一次")
        if any(pos == begin for begin, _, _ in anchors):
            raise ValueError(f"{key} 与其他短语起点相同")
        anchors.append((pos, pos + len(needle), item))
    return sorted(anchors)


def validate_focus(story: dict) -> None:
    """Check editorial anchors before creating audio or loading Pillow."""
    _anchors(story)


def plan(story: dict, cues: list[dict], start: int = 0) -> list[dict]:
    """Return chronological item indices and estimated [start, end) frames within this story."""
    anchors = _anchors(story)
    if not anchors:
        return []
    if type(start) is not int or start < 0 or not cues:
        raise ValueError("visual.focus 缺少有效的故事起点或字幕")
    previous = start
    letters = []
    bounds = []
    for cue in cues:
        a, b = cue.get("start"), cue.get("end")
        stop = cue.get("speech_end", b)
        if (any(type(x) is not int for x in (a, b, stop))
                or not previous <= a < stop <= b or cue.get("story") != cues[0].get("story")):
            raise ValueError("visual.focus 需要同一条口播按时间排列、无重叠的有效字幕区间")
        previous = b
        text = cue.get("text")
        if not isinstance(text, str) or not (part := _compact(text)):
            raise ValueError("visual.focus 无法定位空字幕")
        letters.append(part)
        # Interpolate inside each cue separately. Keep the pause out of its last character.
        edges = [a - start + i * (stop - a) // len(part) for i in range(len(part) + 1)]
        bounds.extend(zip(edges, edges[1:]))
    if "".join(letters) != _compact(story["spoken"]):
        raise ValueError("visual.focus 字幕与口播不一致")
    events = []
    for lo, hi, item in anchors:
        begin, end = bounds[lo][0], bounds[hi - 1][1]
        if events and events[-1]["start"] == begin:
            raise ValueError("visual.focus 短语落在同一帧，请拉开口播间隔")
        events.append(dict(item=item, start=begin, end=max(begin + 1, end)))
    return events


def _position(portrait, kind, count, item):
    """Anchor on the left margin or directly below a horizontal step badge."""
    if portrait:
        left, top, bottom, width = 70, 585, 1410, 940
    else:
        left, top, bottom, width = 96, 330, 801, 1728
    row = (bottom - top) / count
    cy = round(top + (item + .5) * row)
    if kind == "bars":
        return left, cy - 40 if portrait else cy
    if kind == "steps":
        if portrait:
            return left + 3, cy
        return round(left + (item + .5) * width / count), top + 68 + 51
    if kind == "compare":
        if portrait:
            return left, round(top + item * row) + 141
        return round(left + item * width / count), top + 316
    if kind == "stat":
        if item == 0:
            return left, top + (214 if portrait else 290)
        y = top + 366 if portrait else top
        return left if portrait else left + 882, round(y + (item - .5) * (bottom - y) / (count - 1))
    raise ValueError(f"未知图形类型 {kind}")


def _ease(t):
    t = min(1, max(0, t))
    return t * t * (3 - 2 * t)


def overlay(image, *, portrait: bool, desk: str, kind: str, count: int, frame: int,
            duration: int, plan: list[dict]) -> None:
    """Paste small antialiased brackets only in unused gutters, on a fresh RGB frame."""
    if not plan:
        return
    from PIL import Image, ImageDraw

    if kind == "trend":
        from .trend import highlight
        highlight(image, portrait, desk, count, frame, duration, plan)
        return
    ink = "#202322" if desk == "hardware" else "#F0F8F4"
    for i, event in enumerate(plan):
        begin = event["start"]
        following = plan[i + 1]["start"] if i + 1 < len(plan) else duration
        # Give even very close phrases time to cross-fade at 30 fps.
        release = max(begin + 6, min(following, max(begin + 20, event["end"])))
        finish = min(duration - 1, release + 8)  # The final frame doubles as the static cover.
        if not begin <= frame < finish:
            continue
        attack = _ease((frame - begin + 1) / min(6, finish - begin))
        opacity = attack * _ease((finish - frame) / min(8, finish - begin))
        x, y = _position(portrait, kind, count, event["item"])
        # The narrowest gutter spans 34 px. Animate height inside a fixed 20 x 86 px tile.
        mask = Image.new("L", (80, 344))
        draw = ImageDraw.Draw(mask)
        inset = round(72 * (1 - attack))
        points = [(64, 16 + inset), (16, 16 + inset), (16, 327 - inset), (64, 327 - inset)]
        draw.line(points, round(255 * opacity), width=28, joint="curve")
        for u, v in (points[0], points[-1]):
            draw.ellipse((u - 14, v - 14, u + 14, v + 14), round(255 * opacity))
        mask = mask.resize((20, 86), Image.Resampling.BOX)
        if kind == "steps" and not portrait:
            # Leave the horizontal connectors between badges untouched.
            mask = mask.transpose(Image.Transpose.ROTATE_90)
            corner = x - 43, y + 7
        else:
            corner = x - 27, y - 43
        image.paste(ink, corner, mask)
