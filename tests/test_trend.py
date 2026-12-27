"""Synthetic, offline calendar and motion regressions."""

import json
from pathlib import Path
import tempfile
import unittest

from briefcast import issue, motion, speech

try:
    from PIL import Image, ImageChops
except ImportError:
    ImageChops = None
else:
    from briefcast import design, trend


SAMPLE = Path(__file__).resolve().parents[1] / "examples/trend.json"


class TrendIssue(unittest.TestCase):
    def setUp(self):
        self.doc = issue.load(SAMPLE)
        self.v = self.doc["stories"][0]["visual"]

    def test_exact_daily_slots(self):
        dates = self.v["dates"]
        for bad in (dates[:-1], dates[::-1], dates[:1] + dates[2:], dates[:-1] + dates[-2:-1],
                    dates[1:] + ["2026-01-04"], dates[:-1] + ["2026-01-32"]):
            with self.subTest(dates=bad), self.assertRaises(ValueError):
                self.v["dates"] = bad
                issue.validate(self.doc)

    def test_reject_unlabeled_or_unusable_observations(self):
        original = self.v["items"][0]
        for change in ({"values": [None] * 7}, {"values": [10, 20]},
                       {"label": self.v["items"][1]["label"]}, {"delta": -100},
                       *({"values": [5] * 6 + [v]} for v in
                         (True, "20", -1, float("nan"), float("inf"), .123, 1000000))):
            with self.subTest(item=change), self.assertRaises(ValueError):
                self.v["items"][0] = original | change
                issue.validate(self.doc)
        self.v["items"][0] = original
        for field in ("unit", "note"):
            original = self.v[field]
            self.v[field] = ""
            with self.assertRaises(ValueError):
                issue.validate(self.doc)
            self.v[field] = original

    def test_json_precision_is_checked_before_rounding(self):
        self.v["items"][0]["values"][-1] = "TOKEN"
        source = json.dumps(self.doc)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.json"
            for token in ("1e-400", "-1e-400", "1.01000000000000001", "1e99999999999999999999"):
                path.write_text(source.replace('"TOKEN"', token), encoding="utf-8")
                with self.subTest(token=token), self.assertRaisesRegex(ValueError, "精度"):
                    issue.load(path)
            path.write_text(source.replace('"TOKEN"', "999999.99"), encoding="utf-8")
            amount = issue.load(path)["stories"][0]["visual"]["items"][0]["values"][-1]
            self.assertIs(type(amount), float)
            self.assertEqual(amount, 999999.99)

    def test_calendar_uses_cutoff_zone(self):
        self.doc["mode"] = "historical"
        source = self.doc["stories"][0]["sources"][0]
        source.update(kind="primary", locator="模拟记录", published="2026-01-02T14:00:00Z",
                      observed="2026-01-02T15:59:59Z")
        with self.assertRaisesRegex(ValueError, "观察日期"):
            issue.validate(self.doc)
        source["observed"] = "2026-01-02T16:00:00Z"
        issue.validate(self.doc)

    def test_follow_spoken_order(self):
        self.v["items"].reverse()
        self.v["focus"].reverse()
        segments = speech.segments(self.doc)
        cues = [dict(line, start=90*i, end=90*i+90) for i, line in enumerate(segments)]
        plan = motion.plan(self.doc["stories"][0], cues)
        self.assertEqual([row["item"] for row in plan], [3, 2, 1, 0])


@unittest.skipUnless(ImageChops, "静帧测试需要 Pillow")
class TrendFrames(unittest.TestCase):
    def test_no_estimates_or_binary_float_errors(self):
        self.assertEqual(trend._cells([42, None, 400]), ("缺报", "400", "—"))
        self.assertEqual(trend._cells([1, 0, None]), ("0", "缺报", "—"))
        self.assertEqual(trend._cells([5.2, 5.3]), ("5.2", "5.3", "+0.1"))
        self.assertEqual(trend._cells([2.3, 2]), ("2.3", "2", "-0.3"))
        self.assertEqual(trend._cells([0, 0]), ("0", "0", "持平"))

    def test_gap_breaks_flat_trace(self):
        tile = trend._trace([0, 0, None, 0, 0], 424, 64, "white", "black", "gray")
        for x in (62, 362):
            self.assertLess(tile.getpixel((x, 32))[0], 50)
        for x in (162, 262):
            self.assertEqual(tile.crop((x - 5, 0, x + 5, 64)).getcolors(), [(640, (255,)*3)])

    def test_full_dates_and_equal_price_scale_across_rows(self):
        dates = ("2025-12-30", "2025-12-31", "2026-01-01")
        items = (("甲", [0, 0, 50]), ("乙", [900, 900, 950]), ("丙", [9, 9, 9.01]),
                 ("丁", [None, 100, 0]), ("戊", [0, 0, 0]), ("己", [10, None, None]))
        for portrait in (False, True):
            canvas = Image.new("RGB", (1080, 1920) if portrait else (1920, 1080), "white")
            labels, motions = [], []

            def record(text, *args, **kwargs):
                labels.append(text)

            trend.table(canvas, record, portrait, items, dates,
                        "white", "black", "gray", "red", "silver", motions)
            for text in (*dates[-2:], "+0.01", "-100", "持平", "缺报", "—"):
                self.assertIn(text, labels)
            traces = [canvas.crop(box) for _, *box in motions]
            self.assertEqual(traces[0], traces[1])
            self.assertNotEqual(traces[0], traces[2])
            self.assertNotEqual(traces[4], traces[5])

    def test_motion_confined_to_selected_row(self):
        try:
            design._family(None)
        except OSError as e:
            self.skipTest(str(e))
        doc = issue.load(SAMPLE)
        v = doc["stories"][0]["visual"]
        for i in range(2):
            v["items"].append(dict(label="测试" * 8 + str(i), values=[999999.99] * 7))
            v["focus"].append(None)
        issue.validate(doc)
        for p in (False, True):
            for desk in ("hardware", "ai"):
                doc["desk"] = desk
                image = design.draw(doc, 0, 40, 140, "字幕", portrait=p)
                for index in range(6):
                    plan = [dict(item=index, start=30, end=40)]
                    for frame in (29, 80, 139):
                        active = image.copy()
                        motion.overlay(active, portrait=p, desk=desk, kind="trend",
                                       count=6, frame=frame, duration=140, plan=plan)
                        box = ImageChops.difference(image, active).getbbox()
                        if frame == 80:
                            left, top, right, bottom = trend._row(p, 6, index)
                            self.assertEqual(box, (left, top+1, right, bottom-2))
                        else:
                            self.assertIsNone(box)

    def test_trace_sweep_does_not_rewrite_values(self):
        try:
            design._family(None)
        except OSError as e:
            self.skipTest(str(e))
        doc = issue.load(SAMPLE)
        for p in (False, True):
            def draw(frame):
                return design.draw(doc, 0, frame, 180, "字幕", portrait=p)
            first, end = draw(18), draw(28)
            left, top, right, bottom = trend._row(p, 4, 0)
            chart = 806 if p else 1440
            self.assertEqual(first.crop((left, top, chart, bottom)), end.crop((left, top, chart, bottom)))
            self.assertNotEqual(first.crop((chart, top, right, bottom)), end.crop((chart, top, right, bottom)))
