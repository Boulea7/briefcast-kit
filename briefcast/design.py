"""Briefcast 的离线图形层。所有坐标均以最终输出像素为单位。"""

from functools import lru_cache
from math import ceil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .speech import _protected_breaks


@lru_cache(maxsize=8)
def _family(path):
    if path and not Path(path).is_file():
        raise OSError("指定的中文字体文件不存在")
    candidates = [path] if path else [
        "NotoSansCJK-Regular.ttc", "NotoSansSC-Regular.otf",
        "SourceHanSansSC-Regular.otf", "Hiragino Sans GB.ttc",
        "msyh.ttc", "simhei.ttf",
    ]
    for name in candidates:
        # Noto 的标准 CJK 合集按 JP、KR、SC 排列。
        index = 2 if not path and name == "NotoSansCJK-Regular.ttc" else 0
        try:
            ImageFont.truetype(name, 32, index=index)
        except OSError:
            continue
        return name, index
    raise OSError("找不到可用中文字体，请安装 Noto Sans CJK SC 或指定字体文件")


@lru_cache(maxsize=96)
def _face(path, size):
    name, index = _family(path)
    return ImageFont.truetype(name, size, index=index)


def _type(draw, path, text, x, y, width, height, size, color,
          align="left", lines=1, bold=False):
    """按实际墨迹边界居中，长文字优先保留字号并均衡分行。"""
    text = str(text).strip()
    if not text:
        return
    options = []
    protected = _protected_breaks(text)
    breaks = [i for i in range(1, len(text)) if i not in protected
              and text[i] not in "，、。！？）》】；：,.!?%％"
              and text[i - 1] not in "（《【"]
    for count in range(1, min(lines, len(breaks) + 1) + 1):
        cuts = [0]
        for i in range(1, count):
            # Pick the closest safe break and leave enough for subsequent lines.
            target = i * len(text) / count
            choices = breaks[:len(breaks) - (count - i - 1)]
            cuts.append(min((j for j in choices if j > cuts[-1]), key=lambda j: abs(j - target)))
        cuts.append(len(text))
        parts = [text[a:b].strip() for a, b in zip(cuts, cuts[1:])]
        if not all(parts):
            continue
        point = min(size, int(height / (count + .18 * (count - 1))))
        while point > 0:
            face = _face(path, point)
            stroke = max(1, point // 42) if bold else 0
            boxes = [face.getbbox(s, stroke_width=stroke) for s in parts]
            w = max(r - l for l, t, r, b in boxes)
            line = max(point, max(b - t for l, t, r, b in boxes))
            advance = line + round(point * .18)
            h = line + advance * (count - 1)
            if w <= width and h <= height:
                options.append((point, parts, boxes, face, stroke, advance))
                break
            point = min(point - 1, int(point * min(width / max(w, 1), height / h)))
        if point == size:
            break
    if not options:
        raise ValueError("文字无法放入画面")
    point, parts, boxes, face, stroke, advance = max(options, key=lambda o: o[0])
    for i, (part, (l, t, r, b)) in enumerate(zip(parts, boxes)):
        dx = {"left": l, "right": r, "center": (l + r) / 2}[align]
        dy = (i - (len(parts) - 1) / 2) * advance
        draw.text((round(x - dx), round(y + dy - (b + t) / 2)),
                  part, color, face, stroke_width=stroke)


def _mark(image, x, y, hardware, ink, accent, paper):
    # 芯片引脚或分层网络，两种图形均在本地绘制。
    icon = Image.new("RGB", (216, 216), paper)
    d = ImageDraw.Draw(icon)
    if hardware:
        for k in range(48, 180, 40):
            d.line((k, 3, k, 213), ink, 13)
            d.line((3, k, 213, k), ink, 13)
        d.rectangle((24, 24, 192, 192), ink)
        d.rectangle((54, 54, 162, 162), accent)
        d.rectangle((54, 54, 84, 84), paper)
    else:
        for a in (48, 168):
            for b in (24, 108, 192):
                d.line((24, a, 108, b, 192, 108), ink, 9)
        for u, v in [(24, 48), (24, 168), (108, 24), (108, 108),
                     (108, 192), (192, 108)]:
            d.ellipse((u - 20, v - 20, u + 20, v + 20), accent)
    image.paste(icon.resize((72, 72), Image.Resampling.LANCZOS), (x, y - 36))


@lru_cache(maxsize=1)
def _plate(path, portrait, desk, title, date, mode, index, total, headline,
           kind, unit, items, amounts, note, audio, source, source_locator="",
           source_published="", dates=()):
    hardware = desk == "hardware"
    paper, ink, accent, muted, rule = (
        ("#F9F6ED", "#202322", "#BB391A", "#575850", "#D6D2C6") if hardware
        else ("#102724", "#F0F8F4", "#6AE9BF", "#B2CBC2", "#35504B")
    )
    p = portrait
    w, h, left, top, bottom, footer = (
        (1080, 1920, 70, 585, 1410, 1620) if p
        else (1920, 1080, 96, 330, 801, 925)
    )
    right, span, center = w - left, w - 2 * left, w // 2
    im = Image.new("RGB", (w, h), paper)
    d = ImageDraw.Draw(im)
    motions = []

    def label(s, x, y, width, height, size, color=ink, align="left", lines=1, bold=False):
        _type(d, path, s, x, y, width, height, size, color, align, lines, bold)

    head = 116 if p else 85
    _mark(im, left, head, hardware, ink, accent, paper)
    row = 224 if p else head
    start = left if p else right - 710
    title_end = right if p else start - 28
    label(title, left + 98, head, title_end - (left + 98), 102, 53, lines=2, bold=True)
    label(date, start, row, 294, 55, 41, muted)
    mode_text = {"demo": "虚构示例", "historical": "历史回顾", "live": "本期播报"}[mode]
    label(mode_text, (start + right) // 2 + 32, row, 195, 55, 41, accent, "center", bold=True)
    audio_text = {"silent": "静音审片", "say": "合成配音"}.get(audio, "配音稿")
    label(audio_text, right, row, 174, 55, 40, muted, "right")
    line = 286 if p else 150
    d.line((left, line, right, line), ink, 3)
    seq = f"{index + 1:02d} / {total:02d}"
    if p:
        label(seq, left, 346, span, 52, 42, accent, bold=True)
        label(headline, left, 470, span, 178, 77, lines=3, bold=True)
    else:
        label(seq, left, 234, 180, 70, 44, accent, bold=True)
        label(headline, left + 212, 234, span - 212, 140, 83, lines=2, bold=True)

    n = len(items)
    row = (bottom - top) / n
    if kind == "trend":
        from .trend import table
        table(im, label, p, items, dates, paper, ink, muted, accent, rule, motions)
    elif kind == "bars":
        peak = max(amounts)
        origin = left if p else left + 404
        length = span if p else span - 780
        for i, (s, v) in enumerate(items):
            y = round(top + (i + .5) * row)
            ty = y - 40 if p else y
            label(s, left, ty, 535 if p else 360, 112 if p else 96, 54, lines=2)
            label(v, right, ty, 380 if p else 350, 86, 68, ink, "right", bold=True)
            by = y + 45 if p else y
            half = 24 if p else 26
            d.rectangle((origin, by - half, origin + length - 1, by + half), rule)
            pixels = round(length * (amounts[i] / peak)) if peak else 0
            motions.append(("bar", origin, by - half, pixels, 2 * half + 1))
        if not p:
            d.line((origin - 2, top + 6, origin - 2, bottom - 6), muted, 3)
    elif kind == "steps":
        for i, (s, v) in enumerate(items):
            x = left + 54 if p else round(left + (i + .5) * span / n)
            y = round(top + (i + .5) * row) if p else top + 68
            if i:
                d.line((prev_x, prev_y, x, y), rule, 7)
                motions.append(("link", prev_x, prev_y, x, y))
            prev_x, prev_y = x, y
            if p:
                label(s, x + 94, y - 52, span - 148, 60, 45, muted)
                label(v, x + 94, y + 30, span - 148, 98, 69, bold=True)
            else:
                col = int(span / n) - 32
                label(s, x, top + 218, col, 112, 48, muted, "center", 2)
                label(v, x, top + 375, col, 174, 74, ink, "center", 2, True)
        for i in range(n):
            x = left + 54 if p else round(left + (i + .5) * span / n)
            y = round(top + (i + .5) * row) if p else top + 68
            d.ellipse((x - 51, y - 51, x + 51, y + 51), ink)
            label(i + 1, x, y, 80, 74, 52, paper, "center", bold=True)
    elif kind == "compare":
        for i, (s, v) in enumerate(items):
            x = left if p else round(left + i * span / n)
            y = round(top + i * row) if p else top
            col = span if p else int(span / n) - 34
            d.line((x, y, x + col - 1, y), accent, 7)
            motions.append(("fade", x, y + (92 if p else 183),
                            x + col, y + (190 if p else 450)))
            label(s, x, y + (54 if p else 103), col, 68 if p else 140,
                  48, muted, lines=1 if p else 2)
            label(v, x, y + (141 if p else 316), col, 94 if p else 258,
                  78 if p else 104, lines=1 if p else 3, bold=True)
    elif kind == "stat":
        first, value = items[0]
        hero = span if p else 790
        label(first, left, top + (54 if p else 86), hero, 82, 52, muted)
        label(value, left, top + (214 if p else 290), hero, 204 if p else 286,
              176, accent, lines=2, bold=True)
        x = left if p else left + 882
        y = top + 366 if p else top
        step = (bottom - y) / (n - 1)
        for i, (s, v) in enumerate(items[1:]):
            cy = round(y + (i + .5) * step)
            d.line((x, round(y + i * step), right, round(y + i * step)), rule, 3)
            label(s, x, cy, 320, 118, 44, muted, lines=2)
            label(v, right, cy, right - x - 353, 124, 66, ink, "right", 2, True)
        motions.append(("rise", left, top + 103 if p else top + 135,
                        left + hero, top + (322 if p else 445)))
    else:
        raise ValueError(f"未知图形类型 {kind}")

    # Keep the reference and its entire animation below the chart. In portrait
    # the timestamp shares the unit row, leaving a full line for the title.
    if p:
        label(note, left, 1462, span, 88, 40, muted, lines=2)
        label(unit and f"单位  {unit}", left, 1534, 390, 44, 35, muted)
    else:
        label(note, left, 836, span - 460 if unit else span, 50, 39, muted)
        label(unit and f"单位  {unit}", right, 836, 430, 50, 38, muted, "right")
    if source or source_locator or source_published:
        y = 1583 if p else 887
        end = right
        if source_published:
            label(source_published, right, 1534 if p else y, 524, 42, 32, muted, "right")
            if not p:
                end -= 550
        label("来源", left, y, 80, 42, 32, accent, bold=True)

        # Elide long public metadata by measured width instead of shrinking
        # a 180-character locator to an unreadable size.
        face = _face(path, 32)
        def short(text, width):
            if face.getlength(text) <= width:
                return text
            lo, hi = 0, len(text)
            while lo + 1 < hi:
                middle = (lo + hi) // 2
                if face.getlength(text[:middle] + "…") <= width:
                    lo = middle
                else:
                    hi = middle
            return text[:lo].rstrip() + "…"

        x = left + 90
        title = short(source or "未登记来源", (end - x) * (.62 if source_locator else 1))
        width = min(end - x, ceil(face.getlength(title)) + 6)
        label(title, x, y, width, 42, 32)
        if source_locator:
            x += width + 22
            label(short("·  " + source_locator, end - x), x, y, end - x, 42, 32, muted)
        motions.append(("evidence", left, y - 22, span, 44))
    d.rectangle((0, footer, w, h), ink)
    d.rectangle((0, footer - 10, w, footer - 1), rule)
    return im, motions, paper, ink, accent, footer


@lru_cache(maxsize=2)
def _subtitle(path, p, caption, paper, ink):
    w, h = (1080, 300) if p else (1920, 155)
    band = Image.new("RGB", (w, h), ink)
    _type(ImageDraw.Draw(band), path, caption, w // 2, 119 if p else 72,
          w - (140 if p else 192), 190 if p else 130, 78 if p else 69,
          paper, "center", 2, True)
    return band


def draw(issue: dict, story: int, frame: int, duration: int, caption: str, *,
         font: str | None = None, portrait: bool = False) -> Image.Image:
    """渲染一帧 RGB。story 和 frame 从零开始，duration 为本条总帧数。"""
    if not 0 <= story < len(issue["stories"]) or not 0 <= frame < duration:
        raise ValueError("故事序号或帧号越界")
    entry = issue["stories"][story]
    v = entry["visual"]
    source = (entry.get("sources") or [{}])[0]
    base, motions, paper, ink, accent, footer = _plate(
        font, portrait, issue["desk"], issue["title"], issue["date"], issue["mode"],
        story, len(issue["stories"]), entry["title"], v["kind"], v.get("unit", ""),
        tuple((item["label"], tuple(item["values"]) if v["kind"] == "trend" else str(item["value"]))
              for item in v["items"]),
        tuple(item["value"] for item in v["items"]) if v["kind"] == "bars" else (),
        v.get("note", ""), issue.get("audio"), source.get("title") or entry.get("caption_source", ""),
        source.get("locator", ""), source.get("published", ""), tuple(v.get("dates", ())),
    )
    # Reference clips reveal each chapter from a clean paper field. Keep the
    # footer and subtitle safe while easing the editorial plate in over 18f.
    out = base.copy()
    intro = min(1, (frame + 1) / 18)
    intro = intro * intro * (3 - 2 * intro)
    if intro < 1:
        body = (0, 0, base.width, footer)
        blank = Image.new("RGB", (base.width, footer), paper)
        out.paste(Image.blend(blank, base.crop(body), intro), body[:2])
    d = ImageDraw.Draw(out)
    t = min(1, (frame + 1) / min(28, ceil(duration / 3)))
    ease = 1 - (1 - t) ** 3
    chart_count = sum(op != "evidence" for op, *_ in motions)
    for i, (op, x, y, a, b) in enumerate(motions):
        if op == "trace" and t < 1:
            # Reveal the exact polyline. Never interpolate a displayed price.
            edge = x + round((a - x) * (t * t * (3 - 2 * t)))
            if edge < a:
                out.paste(paper, (edge, y, a, b))
        elif op == "bar":
            length = round(a * ease)
            if length:
                d.rectangle((x, y, x + length - 1, y + b - 1), accent)
        elif op == "link":
            fraction = min(1, max(0, t * chart_count - i))
            dx, dy = (52, 0) if a > x else (0, 52)
            if fraction:
                d.line((x + dx, y + dy, round(x + dx + fraction * (a - x - 2 * dx)),
                        round(y + dy + fraction * (b - y - 2 * dy))), accent, 7)
        elif op in ("rise", "fade") and t < 1:
            box = x, y, a, b
            tile = base.crop(box)
            blank = Image.new("RGB", tile.size, paper)
            if op == "rise":
                out.paste(blank, box)
                y += round(24 * (1 - ease))
                opacity = .35 + .65 * ease
            else:
                start = i * .45 / (chart_count - 1)
                opacity = .4 + .6 * min(1, max(0, (t - start) / .55))
            out.paste(Image.blend(blank, tile, opacity), (x, y))
        elif op == "evidence":
            q = min(1, (frame + 1) / min(24, ceil(duration / 3)))
            if q == 1:
                continue
            box = x, y, x + a, y + b
            tile = base.crop(box)
            blank = Image.new("RGB", tile.size, paper)
            opacity = q * q * (3 - 2 * q)
            slide = round(30 * (1 - opacity))
            out.paste(blank, box)
            out.paste(Image.blend(blank, tile, opacity), (x + slide, y))
    out.paste(_subtitle(font, portrait, caption, paper, ink), (0, footer))
    width = ceil(out.width * (frame + 1) / duration)
    d.rectangle((0, footer - 10, width - 1, footer - 1), accent)
    return out
