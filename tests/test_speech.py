"""Synthetic samples only. No speaker playback or downloads."""

import shutil
import struct
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from briefcast.speech import narrate, segments


def issue(*stories):
    return {"stories": [{"spoken": text} for text in stories]}


class SpeechTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "out"

    def clip(self, n, count, rate=48000, channels=1):
        with wave.open(str(self.root / f"{n:03}.wav"), "wb") as f:
            f.setparams((channels, 2, rate, 0, "NONE", "not compressed"))
            f.writeframes(struct.pack("<h", 5000) * channels * count)

    def test_segments(self):
        spoken = "样例测试如果购买虚构产品 Moon 900 Pro，只有满 1,299.99 元，才能享受 30% 折扣。"
        lines = [c["text"] for c in segments(issue(spoken))]
        for token in ("Moon 900 Pro", "1,299.99 元", "只有", "30%"):
            self.assertTrue(any(token in line for line in lines))
        self.assertEqual("".join(lines).replace(" ", ""), spoken.replace(" ", ""))
        self.assertTrue(all(len(line) <= 20 and line[0] not in "，。" for line in lines))
        self.assertEqual(segments(issue("示例中，原价一千元。用券后，还要算上运费。")), [
            {"story": 0, "text": "示例中，原价一千元。"},
            {"story": 0, "text": "用券后，还要算上运费。"},
        ])
        self.assertTrue(any("Q-Car 3.2 Pro" in c["text"] for c in
                            segments(issue("这是虚构产品测试版本 Q-Car 3.2 Pro 512GB 示例。"))))
        for bad in ("   ", "A" * 21):
            with self.assertRaises(ValueError):
                segments(issue(bad))

    def test_silent(self):
        data = issue("算例，含运费。", "商家承担运费。")
        result = narrate(data, self.out)
        self.assertEqual(result["engine"], "silent")
        self.assertEqual(result["fps"], 30)
        self.assertEqual(result["spans"][1]["start"], result["spans"][0]["end"])
        self.assertEqual(result["spans"][-1]["end"], result["frames"])
        with wave.open(str(self.out / "sound.wav")) as f:
            self.assertEqual(f.getparams()[:4], (1, 2, 48000, result["frames"] * 1600))
            self.assertFalse(any(f.readframes(f.getnframes())))

    def test_real_length_fades_and_padding(self):
        self.clip(1, 48001)
        self.clip(2, 48000)
        data = issue("示例中，原价一千元。用券后，还要算上运费。")
        result = narrate(data, self.out, engine="clips", audio_dir=self.root)
        self.assertEqual(result["frames"], 37 + 42)
        self.assertEqual(result["spans"], [{"story": 0, "start": 0, "end": 79}])
        self.assertEqual(result["cues"][1]["start"], 37)
        self.assertEqual((self.out / "captions.srt").read_text(encoding="utf-8"),
                         "1\n00:00:00,000 --> 00:00:01,233\n示例中，原价一千元。\n\n"
                         "2\n00:00:01,233 --> 00:00:02,633\n用券后，还要算上运费。\n\n")
        with wave.open(str(self.out / "sound.wav")) as f:
            self.assertEqual(f.getnframes(), 79 * 1600)
            values = struct.unpack("<48001h", f.readframes(48001))
            self.assertEqual((values[0], values[240], values[-1]), (0, 5000, 0))
            self.assertFalse(any(f.readframes(37 * 1600 - 48001)))
            self.assertTrue(any(f.readframes(48000)))
            self.assertFalse(any(f.readframes(12 * 1600)))

    @unittest.skipUnless(shutil.which("ffmpeg"), "需要 FFmpeg")
    def test_stereo(self):
        self.clip(1, 24000, 24000, 2)
        result = narrate(issue("合成算例。"), self.out, engine="clips", audio_dir=self.root)
        self.assertEqual(result["frames"], 42)

    def test_no_fallback(self):
        data = issue("示例中，原价一千元。用券后，还要算上运费。")
        self.clip(1, 48000)
        for kwargs in [dict(engine="missing"), dict(engine="clips"), dict(voice="abc"),
                       dict(audio_dir=self.root), dict(engine="clips", audio_dir=self.root)]:
            with self.assertRaises(ValueError):
                narrate(data, self.out, **kwargs)
        self.assertFalse((self.out / "sound.wav").exists())
        self.clip(2, 30 * 48000)
        with self.assertRaisesRegex(ValueError, "30 秒"):
            narrate(data, self.out, engine="clips", audio_dir=self.root)

    @patch.object(sys, "platform", "darwin")
    @patch("briefcast.speech._run")
    def test_say_stdin(self, run):
        def fake_run(args, data=b""):
            if args[-1] == "?":
                return "Demo (中文)    zh_CN    # 测试".encode()
            self.assertEqual(args[1:3], ["-v", "Demo (中文)"])
            self.assertNotIn("-n", args)
            self.assertEqual(data, b"-n")
            self.clip(1, 48000)
            (self.root / "001.wav").replace(args[args.index("-o") + 1])
        run.side_effect = fake_run
        narrate(issue("-n"), self.out, engine="say", voice="Demo")
        with self.assertRaises(ValueError):
            narrate(issue("测试。"), self.out, engine="say", voice="-n")
