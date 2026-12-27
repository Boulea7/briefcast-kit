"""Daily comparisons. Source observations stay at their calendar positions."""
from decimal import Decimal

from PIL import Image, ImageDraw


def _row(portrait, count, index):
    left, top, right, bottom = (70, 661, 1010, 1406) if portrait else (96, 393, 1824, 799)
    h = (bottom - top) / count
    return left, round(top + index * h), right, round(top + (index + 1) * h)


def _cells(values):
    def number(x):
        return format(Decimal(str(x)).normalize(), "f") if x else "0"

    before, now = values[-2:]
    cells = [number(x) if x is not None else "缺报" for x in (before, now)]
    if before is None or now is None:
        return *cells, "—"
    change = Decimal(str(now)) - Decimal(str(before))
    delta = ("+" if change > 0 else "") + number(change) if change else "持平"
    return *cells, delta


def _extent(values):
    valid = [x for x in values if x is not None]
    return min(valid), max(valid)


def _trace(values, width, height, paper, color, muted, *, span=None):
    # Antialias once on the cached plate. Crosses are missing slots, never zeros.
    scale = 3
    tile = Image.new("RGB", (width * scale, height * scale), paper)
    d = ImageDraw.Draw(tile)
    low, high = _extent(values)
    if span is None:
        span = high - low
    middle = (high + low) / 2
    step = (width - 24) / (len(values) - 1)
    radius = min(5, int(step / 3))
    previous = None
    for index, value in enumerate(values):
        x = round((12 + index * step) * scale)
        if value is None:
            previous = None
            y = tile.height // 2
            r = radius * scale
            for offset in (-r, r):
                d.line((x - r, y - offset, x + r, y + offset), muted, 2 * scale)
            continue
        fraction = .5 + (middle - value) / span if span else .5
        y = round((11 + fraction * (height - 22)) * scale)
        if previous:
            d.line((*previous, x, y), color, 4 * scale)
        r = (radius + 3 if index == len(values) - 1 else radius) * scale
        d.ellipse((x - r, y - r, x + r, y + r), color)
        previous = x, y
    return tile.resize((width, height), Image.Resampling.LANCZOS)


def table(im, label, portrait, items, dates, paper, ink, muted, accent, rule, motions):
    d = ImageDraw.Draw(im)
    p = portrait
    left, start, right, _ = _row(p, len(items), 0)
    top = 585 if p else 330
    d.rectangle((left, top, right - 1, start - 1), ink)
    y = (start + top) // 2
    # Keep the entire date visible even for old data and Dec 31 to Jan 1.
    columns = ((190, 208), (420, 218), (669, 248)) if p else (
        (760, 222), (1010, 240), (1286, 276))
    if not p:
        label("项目", left + 24, y, 470, 48, 34, paper)
    for (x, width), text in zip(columns, (*dates[-2:], "日变化")):
        label(text, x, y, width, 46, 36, paper, "center")
    x0 = 806 if p else 1440
    w = right - 16 - x0
    label(f"{len(dates)} 天 · 同尺度", x0 + w // 2, y, w, 48, 34, paper, "center")

    # Use one price-per-pixel scale but center each series independently.
    # A large baseline difference should not flatten two similar daily moves.
    span = max(high - low for low, high in (_extent(values) for _, values in items))
    rows = [_row(p, len(items), i) for i in range(len(items))]
    h = min(105 if p else 87, min(b - a for _, a, _, b in rows) - 10)
    for (name, values), (_, a, _, b) in zip(items, rows):
        d.line((left, b - 1, right - 1, b - 1), rule, 2)
        cy = (a + b) // 2
        label(name, left + 22, cy - 29 if p else cy, 690 if p else 524, 49, 42, ink)
        cells = _cells(values)
        height = 58 if p else min(68, b - a - 8)
        for col, ((x, width), text) in enumerate(zip(columns, cells)):
            color = muted if not col or text in ("缺报", "—", "持平") else ink
            if col == 2 and text.startswith(("+", "-")):
                color = accent if text.startswith("+") else ("#007266" if ink == "#202322" else "#86C8FF")
            size = (46, 50, 62)[col]
            label(text, x, cy + 26 if p else cy, width, height, size, color, "center",
                  bold=col > 0 and text not in ("缺报", "—"))
        y = round(cy - h / 2)
        im.paste(_trace(values, w, h, paper, ink, muted, span=span), (x0, y))
        motions.append(("trace", x0, y, x0 + w, y + h))


def highlight(image, portrait, desk, count, frame, duration, plan):
    """Hold the selected row through its explanation, then crossfade."""
    from .motion import _ease

    accent = "#BB391A" if desk == "hardware" else "#6AE9BF"
    for i, event in enumerate(plan):
        begin = event["start"]
        end = plan[i + 1]["start"] if i + 1 < len(plan) else duration - 9
        if not begin <= frame < min(duration - 1, end + 8):
            continue
        attack = _ease((frame - begin + 1) / 8)
        alpha = attack * _ease((end + 7 - frame) / 8)
        x, y, right, bottom = _row(portrait, count, event["item"])
        d = ImageDraw.Draw(image, "RGBA")
        d.rectangle((x, y + 1, right - 1, bottom - 3), accent + f"{round(31 * alpha):02x}")
        middle = (y + bottom) / 2
        half = (bottom - y - 6) * attack / 2
        d.rectangle((x, middle - half, x + 8, middle + half), accent + f"{round(255 * alpha):02x}")
