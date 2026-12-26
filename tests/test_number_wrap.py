"""Numeric units stay together in the recording script and the on-screen layout."""

import unittest
from unittest.mock import Mock, patch

from briefcast import speech

try:
    from briefcast import design
except ModuleNotFoundError as exc:
    if exc.name != "PIL":
        raise
    design = None


class NumberWrapTest(unittest.TestCase):
    def test_narration_keeps_magnitude(self):
        for number in ("1234万人", "1234 亿", "12.34 万人", "1,234.56 亿元"):
            with self.subTest(number=number):
                text = f"这款产品月活达到{number}后仍然保持两位数增长。"
                cues = speech.segments({"stories": [{"spoken": text}]})
                self.assertTrue(any(number in cue["text"] for cue in cues))
                self.assertTrue(all(len(cue["text"]) <= 20 for cue in cues))
                self.assertEqual("".join(cue["text"] for cue in cues).replace(" ", ""),
                                 text.replace(" ", ""))

    @unittest.skipUnless(design, "需要 Pillow")
    def test_layout_never_splits_price_or_model(self):
        # Use fixed glyph metrics so this runs without installing a CJK font.
        def face(path, size):
            font = Mock()
            font.getbbox.side_effect = lambda s, **kw: (0, 0, size * len(s), size)
            return font

        with patch.object(design, "_face", side_effect=face):
            for text, token, lines in (
                ("这款显卡降至12999.99元。", "12999.99元", 2),
                ("目前已覆盖1234万人。", "1234万人", 2),
                ("新款 Moon 900 Pro 正式上市", "Moon 900 Pro", 3),
                ("1234567890123456", "1234567890123456", 3),
                ("A" * 24, "A" * 24, 2),
            ):
                with self.subTest(text=text):
                    draw = Mock()
                    design._type(draw, None, text, 540, 119, 940, 190, 78, "white", "center", lines, True)
                    parts = [call.args[1] for call in draw.text.call_args_list]
                    self.assertTrue(any(token in part for part in parts))
                    self.assertEqual("".join(parts).replace(" ", ""), text.replace(" ", ""))
                    if "12999" in text:
                        self.assertEqual(parts, ["这款显卡降至", "12999.99元。"])
