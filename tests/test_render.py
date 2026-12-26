import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, call, patch

from briefcast import render, design


class RenderTest(unittest.TestCase):
    def test_chapter_intro_eases_plate_in(self):
        try:
            design._family(None)
        except OSError as exc:
            self.skipTest(str(exc))
        issue = {"desk": "hardware", "title": "样片", "date": "2026-01-01", "mode": "demo",
                 "stories": [{"title": "算例", "spoken": "开场", "caption_source": "来源",
                              "visual": {"kind": "bars", "items": [{"label": "显卡", "value": 10}],
                                         "focus": [None]}}]}
        first = design.draw(issue, 0, 0, 90, "开场", portrait=False)
        settled = design.draw(issue, 0, 24, 90, "开场", portrait=False)
        self.assertNotEqual(first.getpixel((120, 60)), settled.getpixel((120, 60)))
        self.assertEqual(first.getpixel((960, 1000)), settled.getpixel((960, 1000)))

    def setUp(self):
        self.timeline = {
            "frames": 43,
            "chapters": [{"story": 0, "start": 0, "end": 43, "title": "虚构算例"}],
        }
        self.report = {
            "streams": [
                {"codec_type": "video", "codec_name": "h264", "pix_fmt": "yuv420p",
                 "width": 1920, "height": 1080, "avg_frame_rate": "30/1",
                 "nb_frames": "43", "nb_read_packets": "43",
                 "start_time": "0.000000", "duration": "1.433333"},
                {"codec_type": "audio", "codec_name": "aac", "channels": 1,
                 "sample_rate": "48000", "nb_read_packets": "69", "nb_frames": "69",
                 "start_time": "0.000000", "duration": "1.434000"},
                {"codec_type": "data"},
            ],
            "format": {"duration": "1.434000"},
            "chapters": [{"tags": {"title": "虚构算例"},
                          "start_time": "0.000000", "end_time": "1.433000"}],
        }

    def test_probe_rounding_and_failures(self):
        size = 1920, 1080
        render._verify(self.report, size, self.timeline)
        video, audio, _ = self.report["streams"]
        for obj, changes in [
            (video, {"nb_read_packets": "42"}), (audio, {"duration": "1.42"}),
            (audio, {"channels": 2}), (video, {"width": 1080}),
            (video, {"avg_frame_rate": "0/0"}), (self.report, {"chapters": []}),
            (self.report["chapters"][0], {"start_time": "0.010"}),
            (self.report["chapters"][0], {"tags": {"title": "题目不符"}}),
        ]:
            with self.subTest(changes=changes), patch.dict(obj, changes):
                with self.assertRaisesRegex(ValueError, "ffprobe"):
                    render._verify(self.report, size, self.timeline)

    def test_metadata(self):
        chapter = self.timeline["chapters"][0]
        chapter["title"] = r"算例#1;A=B\C"
        text = render._metadata([chapter])
        self.assertIn("TIMEBASE=1/30\nSTART=0\nEND=43\n", text)
        self.assertIn(r"title=算例\#1\;A\=B\\C", text)
        chapter["title"] = "算例\n[CHAPTER]"
        with self.assertRaises(ValueError):
            render._metadata([chapter])

    def test_story_clock_continues_across_cues(self):
        draw = Mock()
        frames = render._frames(draw, {
            "spans": [{"start": 0, "end": 3}, {"start": 3, "end": 4}],
            "cues": [{"story": 0, "start": 0, "end": 1, "text": "甲"},
                     {"story": 0, "start": 1, "end": 3, "text": "乙"},
                     {"story": 1, "start": 3, "end": 4, "text": "丙"}],
        })
        next(frames)
        draw.assert_called_once_with(0, 0, 3, "甲")
        self.assertEqual(len(list(frames)), 3)
        self.assertEqual(draw.call_args_list, [call(0, 0, 3, "甲"), call(0, 1, 3, "乙"),
                                               call(0, 2, 3, "乙"), call(1, 0, 1, "丙")])

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "需要 Pillow")
    @patch("briefcast.design.draw")
    @patch("briefcast.render._encode")
    @patch("briefcast.render._probe")
    def test_publish_after_verification(self, probe, encode, draw):
        issue = {"title": "虚构刊物", "stories": [
            {"title": "虚构算例", "spoken": "这是虚构算例，单价一百元，运费五元。",
             "sources": [{"title": "虚构来源"}]}]}
        draw.return_value.save.side_effect = lambda path: path.touch()
        encode.side_effect = lambda work, size, frames: (work / "video.mp4").touch()
        with TemporaryDirectory() as temp:
            out = Path(temp)
            probe.side_effect = ValueError("校验失败")
            with self.assertRaisesRegex(ValueError, "校验失败"):
                render.render(issue, out)
            self.assertEqual(list(out.iterdir()), [])
            probe.side_effect = None
            summary = render.render(issue, out, portrait=True)
            self.assertEqual(set(summary["files"]), {p.name for p in out.iterdir()})
            self.assertEqual(probe.call_args.args[1], (1080, 1920))
            self.assertNotIn("audio", issue)
            self.assertEqual(draw.call_args.args[0]["stories"][0]["caption_source"], "虚构来源")
            timeline = json.loads((out / "timeline.json").read_text(encoding="utf-8"))
            self.assertEqual(timeline["chapters"][0]["end"], timeline["cues"][-1]["end"])
            self.assertEqual(timeline["frames"], summary["frames"])
            json.dumps(summary)
            with self.assertRaises(FileExistsError):
                render.render(issue, out)

class EvidenceBindingTests(unittest.TestCase):
    def test_missing_media_is_explicit(self):
        issue = {"stories": [{"id": "story", "sources": [{"id": "src"}]}]}
        timeline = {"cues": [{"story": 0, "start": 4, "end": 9}]}
        rows = render._evidence_bindings(issue, timeline)
        self.assertEqual(rows[0]["sentence_id"], "story:cue-1")
        self.assertEqual(rows[0]["status"], "missing")
        self.assertIsNone(rows[0]["asset_id"])
        self.assertIsNone(rows[0]["frame_range"])

    def test_legacy_media_is_not_bound_even_if_ranges_overlap(self):
        issue = {"stories": [{"id": "story", "sources": [{"id": "src"}],
                             "evidence": [{"evidence_id": "ev1", "asset_id": "asset1",
                                            "frame_range": [12, 27]}]}]}
        issue["stories"][0]["sources"].append({"id": "more"})
        timeline = {"cues": [{"story": 0, "start": 4, "end": 19},
                             {"story": 0, "start": 19, "end": 29},
                             {"story": 0, "start": 29, "end": 43}]}
        rows = render._evidence_bindings(issue, timeline)
        self.assertEqual([row["status"] for row in rows], ["missing"] * 3)
        self.assertTrue(all(row["source_range"] is None and row["display_range"] is None
                            and row["asset_id"] is None for row in rows))
