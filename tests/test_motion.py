"""Narration timing and visual safety across all plate layouts."""

import unittest

from briefcast import motion

try:
    from PIL import Image, ImageChops
except ImportError:
    Image = None
else:
    from briefcast import design


def story(*focus):
    return {"spoken": "先看 A  B，再看乙。", "visual": {"items": [{}, {}, {}], "focus": list(focus)}}


CUES = [
    dict(text="先看 A", start=90, speech_end=120, end=126),
    dict(text="B，再看乙。", start=126, speech_end=174, end=186),
]


class TimingTest(unittest.TestCase):
    def test_reverse_order_cross_cue_and_pause(self):
        self.assertEqual(motion.plan(story("乙", None, " AB "), CUES, 90), [
            dict(item=2, start=20, end=44), dict(item=0, start=68, end=76),
        ])

    def test_same_cue(self):
        cue = dict(text="先看AB，再看乙。", start=0, end=90)
        self.assertEqual(motion.plan(story("先", "再看", "乙"), [cue]), [
            dict(item=0, start=0, end=10), dict(item=1, start=50, end=70),
            dict(item=2, start=70, end=80),
        ])

    def test_opt_out(self):
        entry = story(None, None, None)
        self.assertEqual(motion.plan(entry, []), [])
        del entry["visual"]["focus"]
        self.assertEqual(motion.plan(entry, []), [])

    def test_reject_ambiguous_or_invalid(self):
        for focus in [None, "ABC", [], ["乙"], ["先", "先看", None], [None, "看", None],
                      [None, False, None], [None, "  ", None], [None, "丙", None]]:
            entry = story()
            entry["visual"]["focus"] = focus
            with self.subTest(focus=focus), self.assertRaisesRegex(ValueError, "focus"):
                motion.validate_focus(entry)
        entry = story("哈哈", None, None)
        entry["spoken"] = "哈哈哈"
        with self.assertRaises(ValueError):
            motion.validate_focus(entry)

    def test_invalid_timeline(self):
        entry = story("先", "看 A", None)
        for change in [dict(start=89), dict(end=127), dict(speech_end=127), dict(text=""),
                       dict(text="误"), dict(story=1), dict(start=90.0), dict(speech_end=91)]:
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "focus"):
                motion.plan(entry, [CUES[0] | change, CUES[1]], 90)
        for cues in [[], CUES[:1], CUES[::-1]]:
            with self.assertRaises(ValueError):
                motion.plan(entry, cues, 90)


@unittest.skipUnless(Image, "需要 Pillow")
class OverlayTest(unittest.TestCase):
    def test_timing(self):
        def intensity(frame, events):
            image = Image.new("RGB", (1920, 1080), "white")
            motion.overlay(image, portrait=False, desk="hardware", kind="bars", count=2,
                           frame=frame, duration=80, plan=events)
            return 255 - image.crop((60, 330, 96, 801)).getextrema()[0][0]
        self.assertEqual(intensity(20, []), 0)
        events = [dict(item=0, start=10, end=16)]
        levels = [intensity(i, events) for i in range(40)]
        self.assertEqual(levels[:10], [0] * 10)
        self.assertTrue(all(levels[i] < levels[i + 1] for i in range(9, 15)))
        self.assertTrue(all(levels[i] > levels[i + 1] for i in range(30, 38)))
        self.assertEqual(levels[38:], [0, 0])
        self.assertEqual(intensity(79, [dict(item=0, start=60, end=75)]), 0)
        events.append(dict(item=1, start=11, end=17))
        self.assertGreater(intensity(15, events), 200)

    def test_only_paper_changes(self):
        try:
            design._family(None)
        except OSError as exc:
            self.skipTest(str(exc))
        for portrait in (False, True):
            for desk, paper in [("hardware", (249, 246, 237)), ("ai", (16, 39, 36))]:
                for kind in ("bars", "steps", "compare", "stat"):
                    for count in (2, 3, 4):
                        with self.subTest(portrait=portrait, desk=desk, kind=kind, count=count):
                            items = [dict(label="示例" * 6, value=i if kind == "bars" else "文字" * 8)
                                     for i in range(count)]
                            entry = dict(title="内容", visual=dict(kind=kind, items=items))
                            issue = dict(desk=desk, title="样刊", mode="demo",
                                         date="2026-01-03", stories=[entry])
                            base = design.draw(issue, 0, 40, 120, "", portrait=portrait)
                            positions = set()
                            for item in range(count):
                                image = base.copy()
                                motion.overlay(image, portrait=portrait, desk=desk, kind=kind,
                                               count=count, frame=40, duration=120,
                                               plan=[dict(item=item, start=30, end=50)])
                                box = ImageChops.difference(base, image).getbbox()
                                self.assertIsNotNone(box)
                                self.assertEqual(base.crop(box).getcolors(), [
                                    ((box[2] - box[0]) * (box[3] - box[1]), paper)])
                                positions.add(box)
                            self.assertEqual(len(positions), count)
