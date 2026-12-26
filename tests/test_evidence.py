import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from briefcast import evidence, issue, render, speech
from briefcast.__main__ import parser, execute


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.work = Path(root.name)
        path = self.work / "card.png"
        Image.new("RGB", (320, 180), "#ff00ff").save(path)
        self.doc = issue.load(Path(__file__).resolve().parents[1] / "examples" / "ai.json")
        self.doc["stories"] = [self.doc["stories"][0]]
        self.story = self.doc["stories"][0]
        self.rec = dict(evidence_id="screen", source_id="sample-quota", cue=3,
                        caption=speech.segments(self.doc)[2]["text"], asset_id=path.name,
                        source_range=[0, 1], sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        self.story["evidence"] = [self.rec]

    def test_invalid_cue_asset_or_source(self):
        issue.validate(self.doc)
        for change in (dict(cue=True), dict(cue=4), dict(cue=0), dict(cue=2), dict(caption="旧文案"),
                       dict(source_id="another"), dict(asset_id="../outside.png"), dict(sha256="bad"),
                       dict(source_range=[1, 2]), dict(source_range=[0, 2]), dict(source_range=[0, True]),
                       dict(display_range=[4, 5])):
            with self.subTest(change=change), patch.dict(self.rec, change), self.assertRaises(ValueError):
                issue.validate(self.doc)
        self.story["evidence"].append(dict(self.rec, evidence_id="second"))
        with self.assertRaisesRegex(ValueError, "重复"):
            issue.validate(self.doc)
        self.story["evidence"][1].update(cue=1, caption=speech.segments(self.doc)[0]["text"],
                                         sha256="0"*64)
        with self.assertRaisesRegex(ValueError, "冲突"):
            issue.validate(self.doc)

    def test_missing_file_changed_bytes_and_symlink(self):
        for rec, folder in ((self.rec, None), (dict(self.rec, asset_id="missing.png"), self.work),
                            (dict(self.rec, sha256="0"*64), self.work)):
            with self.assertRaises(ValueError):
                evidence.still(rec, folder, (320, 180))
        (self.work / "linked.png").symlink_to(self.work / "card.png")
        with self.assertRaises(ValueError):
            evidence.still(dict(self.rec, asset_id="linked.png"), self.work, (320, 180))

    def test_interrupted_interval_is_not_bound(self):
        timeline = dict(frames=4, spans=[dict(start=0, end=4)], cues=[
            dict(story=0, start=0, end=1, text="甲"), dict(story=0, start=1, end=2, text="乙"),
            dict(story=0, start=2, end=4, text=self.rec["caption"])])
        rows = timeline["evidence_bindings"] = evidence.bindings(self.doc, timeline)
        def draw(*args):
            return Image.new("RGB", (1, 1))
        frames = render._frames(draw, timeline, lambda *args: draw)
        for _ in range(3):
            next(frames)
        frames.close()
        self.assertEqual([r["status"] for r in rows], ["missing", "missing", "pending"])
        self.assertIsNone(rows[-1]["display_range"])
        timeline["frames"] = 3
        with self.assertRaises(ValueError):
            evidence.bindings(self.doc, timeline)

    @unittest.skipUnless(shutil.which("ffmpeg"), "需要 FFmpeg")
    def test_original_media_frame_must_decode(self):
        path = self.work / "source.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "color=c=red:s=32x24", "-frames:v", "1", "-c:v", "mpeg4",
                        "-threads", "1", str(path)], check=True)
        self.rec.update(asset_id=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertGreater(evidence.still(self.rec, self.work, (32, 24)).getpixel((0, 0))[0], 240)
        self.rec.update(source_range=[1, 2])
        with self.assertRaisesRegex(ValueError, "越界"):
            evidence.still(self.rec, self.work, (32, 24))

    @patch("briefcast.render._probe")
    @patch("briefcast.render._encode")
    @patch("briefcast.design.draw")
    def test_only_matching_cue_is_drawn_and_counted(self, draw, encode, probe):
        self.story["sources"].append(dict(id="second", title="第二来源", url="https://example.org/b"))
        self.rec.update(source_id="second")
        self.story["evidence"].append(dict(evidence_id="old", asset_id="old-file", frame_range=[0, 30]))
        self.story["visual"].pop("focus")
        (self.work / "issue.json").write_text(json.dumps(self.doc))
        args = parser().parse_args(["render", str(self.work / "issue.json"), "--out",
                                    str(self.work / "out"), "--media-dir", str(self.work)])
        seen = []
        def paint(doc, i, frame, length, text, **kwargs):
            seen.append(doc["stories"][i]["sources"][0]["id"])
            return Image.new("RGB", (1920, 1080))
        def consume(work, size, frames):
            for n, buf in enumerate(frames):
                x = (540 * 1920 + 960) * 3
                self.assertEqual(buf[x:x+3] == bytes([255, 0, 255]), n >= 268)
                self.assertEqual(seen[-1], "second" if n >= 268 else "sample-quota")
            (work / "video.mp4").touch()
        draw.side_effect = paint
        encode.side_effect = consume
        summary = execute(args)
        self.assertEqual((summary["bound_cues"], summary["total_cues"]), (1, 3))
        result = json.loads((self.work / "out" / "timeline.json").read_text())
        self.assertEqual(result["evidence_version"], 2)
        rows = result["evidence_bindings"]
        self.assertEqual([r["status"] for r in rows], ["missing", "missing", "bound"])
        self.assertEqual(rows[-1]["source_range"], [0, 1])
        self.assertEqual(rows[-1]["display_range"], [268, 329])
        self.assertEqual(result["unassigned_evidence"][0]["frame_range"], [0, 30])
