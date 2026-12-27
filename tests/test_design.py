"""离线静帧检查，全部输入为合成算例。"""

import unittest

try:
    from PIL import ImageChops
except ImportError:
    ImageChops = None
else:
    from briefcast import design, motion


def sample(kind, values):
    return {
        "desk": "hardware", "title": "样刊" * 15, "mode": "demo",
        "date": "2026-01-03", "audio": "silent",
        "stories": [{
            "title": "虚构算例标题" * 5,
            "caption_source": "示例" * 7,
            "visual": {
                "kind": kind, "note": "虚构注释" * 8, "unit": "单位" * 4,
                "items": [{"label": "示例" * 6, "value": v} for v in values],
            },
        }],
    }


@unittest.skipUnless(ImageChops, "静帧测试需要 Pillow")
class DesignTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            design._family(None)
        except OSError as exc:
            raise unittest.SkipTest(str(exc))

    def test_max_copy_motion_and_rest(self):
        for portrait in (False, True):
            region = (0, 580, 1080, 1410) if portrait else (0, 330, 1920, 801)
            for kind in ("bars", "steps", "stat", "compare"):
                with self.subTest(portrait=portrait, kind=kind):
                    issue = sample(kind, [0, 2, 3, 4] if kind == "bars" else ["文字" * 8] * 4)
                    if kind in ("steps", "stat"):
                        issue.update(desk="ai", mode="historical")

                    def render(t):
                        im = design.draw(issue, 0, t, 120, "字幕" * 10, portrait=portrait)
                        self.assertEqual(im.mode, "RGB")
                        self.assertEqual(im.size, (1080, 1920) if portrait else (1920, 1080))
                        return im.crop(region)

                    first, steady, end = map(render, (0, 40, 119))
                    self.assertIsNotNone(ImageChops.difference(first, steady).getbbox())
                    self.assertIsNone(ImageChops.difference(steady, end).getbbox())

    def test_zero_and_scale(self):
        for portrait in (False, True):
            for values in ([0, 1, 2, 4], [0, 0, 0, 0]):
                im = design.draw(sample("bars", values), 0, 59, 60, "", portrait=portrait)
                top, row, origin, width = (630, 825 / 4, 70, 940) if portrait else (330, 471 / 4, 500, 948)
                for i, value in enumerate(values):
                    y = round(top + (i + .5) * row)
                    pixels = [im.getpixel((x, y)) == (187, 57, 26) for x in range(origin, origin + width)]
                    length = value * width // 4
                    self.assertEqual(pixels, [True] * length + [False] * (width - length))

    def test_wide_title_leaves_a_gutter_before_date(self):
        issue = sample("stat", [1, 2])
        for length in (17, 18, 19, 20, 30):
            with self.subTest(length=length):
                issue["title"] = "周" * length
                im = design.draw(issue, 0, 40, 90, "")
                gutter = im.crop((1088, 30, 1112, 142))
                self.assertEqual(gutter.getcolors(), [(24 * 112, im.getpixel((0, 0)))])

    def test_cache_and_credits(self):
        issue = sample("stat", [1, 2])

        def render():
            return design.draw(issue, 0, 70, 90, "示例")

        first = render()
        first.putpixel((0, 0), (0, 0, 0))
        self.assertNotEqual(first.getpixel((0, 0)), render().getpixel((0, 0)))
        issue.update(audio="say")
        voice = render()
        self.assertNotEqual(first.crop((1600, 0, 1900, 140)), voice.crop((1600, 0, 1900, 140)))
        issue["stories"][0].pop("caption_source")
        self.assertNotEqual(voice.crop((96, 865, 1824, 909)), render().crop((96, 865, 1824, 909)))
        issue.update(audio="clips")
        clips = render()
        issue.pop("audio")
        self.assertEqual(clips, render())

    def test_source_row_never_covers_chart_title_focus_or_subtitles(self):
        for portrait in (False, True):
            top, bottom, right = (1512, 1605, 1040) if portrait else (865, 909, 1854)
            for kind in ("bars", "steps", "stat", "compare"):
                with self.subTest(portrait=portrait, kind=kind):
                    issue = sample(kind, [1, 2, 3, 4])
                    story = issue["stories"][0]
                    story.pop("caption_source")
                    if kind == "stat":
                        story["visual"]["items"][1] = {"label": "RTX 5070", "value": "3.68%"}

                    def render(frame):
                        image = design.draw(issue, 0, frame, 120, "字幕" * 10, portrait=portrait)
                        motion.overlay(image, portrait=portrait, desk="hardware", kind=kind,
                                       count=4, frame=frame, duration=120,
                                       plan=[dict(start=0, end=110, item=1)])
                        return image

                    frames = (1, 11, 17, 23, 60)
                    plain = [render(t) for t in frames]
                    story["sources"] = [{
                        "id": "src", "title": "官方" * 40, "locator": "定位" * 90,
                        "published": "2026-01-03T07:30:00+08:00",
                    }]
                    for t, original in zip(frames, plain):
                        bounds = ImageChops.difference(original, render(t)).getbbox()
                        self.assertIsNotNone(bounds)
                        self.assertGreaterEqual(bounds[1], top)
                        self.assertLessEqual(bounds[2], right)
                        self.assertLessEqual(bounds[3], bottom)

    def test_reference_appears_after_intro_and_does_not_repeat(self):
        issue = sample("stat", [1, 2])
        issue["stories"][0]["sources"] = [{"title": "官方公告", "locator": "第 2 节"}]

        def row(t):
            return design.draw(issue, 0, t, 90, "字幕").crop((96, 865, 1824, 909))

        self.assertNotEqual(row(17), row(23))
        self.assertEqual(row(23), row(60))

    def test_invalid_inputs(self):
        issue = sample("steps", [1, 2])
        for story, frame in [(-1, 0), (1, 0), (0, -1), (0, 60)]:
            with self.assertRaises(ValueError):
                design.draw(issue, story, frame, 60, "")
        with self.assertRaises(OSError):
            design.draw(issue, 0, 0, 60, "", font="missing-example-font.otf")
