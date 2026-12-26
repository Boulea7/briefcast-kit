"""All delivery tests use a fake transport, fake configuration and isolated ledger."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from briefcast import feishu


def issue(text="新闻详情", url="https://example.com/a?q=(b)&tag=c"):
    return {
        "id": "sample",
        "title": "硬件日报",
        "date": "2026-12-26",
        "desk": "hardware",
        "stories": [{
            "id": "one",
            "title": "新产品",
            "spoken": "口播稿",
            "detail": text,
            "sources": [{"title": "产品页", "url": url}],
            "visual": {},
        }],
    }


class CardsTest(unittest.TestCase):
    def test_schema_and_literal_text(self):
        injection = '<at id=all></at>[假链接](javascript:alert(1))'
        sample = issue(injection)
        sample["title"] = injection
        sample["stories"][0]["sources"][0]["title"] = injection
        before = deepcopy(sample)
        [message] = feishu.cards(sample)
        self.assertEqual(sample, before)
        self.assertEqual(message["msg_type"], "interactive")
        card = message["card"]
        self.assertEqual(card["schema"], "2.0")
        self.assertEqual(card["header"]["title"], {"tag": "plain_text", "content": injection})
        heading, paragraph, button = card["body"]["elements"]
        self.assertEqual(heading["text"]["tag"], "plain_text")
        self.assertEqual(paragraph["text"]["tag"], "plain_text")
        self.assertEqual(paragraph["text"]["content"], injection)
        self.assertEqual(button["text"]["tag"], "plain_text")
        self.assertEqual(button["behaviors"], [
            {"type": "open_url", "default_url": sample["stories"][0]["sources"][0]["url"]}
        ])

    def test_custom_port_is_preserved(self):
        url = "https://example.com:9443/daily"
        [message] = feishu.cards(issue(url=url))
        button = message["card"]["body"]["elements"][-1]
        self.assertEqual(button["behaviors"][0]["default_url"], url)
        self.assertIn("example.com:9443", button["text"]["content"])

    def test_invalid_source_rejected_without_echo(self):
        for url in ["javascript:alert(1)", "https://example.com@other.org", "//example.com",
                    "https://example.com\\@other.org/", "https://example.com/%0a",
                    "https://example.com/\n", "https://example.com/<at>",
                    "https://127.0.0.1", "https://example.com:65536/", "https://example.com:0/", "https://[broken"]:
            with self.subTest(url=url), self.assertRaises(ValueError) as exc:
                feishu.cards(issue(url=url))
            self.assertNotIn(url, str(exc.exception))

    def test_size_and_content_with_multibyte_and_json_escapes(self):
        raw = '测试🤝"\\。' * 9250
        messages = feishu.cards(issue(raw))
        self.assertGreater(len(messages), 1)
        chunks = []
        for i, message in enumerate(messages, 1):
            data = feishu._signed(message, "fixture")
            body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
            self.assertLessEqual(len(body), 20_000)
            card = message["card"]
            self.assertTrue(card["header"]["subtitle"]["content"].endswith(f"{i}/{len(messages)}"))
            chunks.extend(item["text"]["content"] for item in card["body"]["elements"]
                          if item["tag"] == "div" and item["text"]["text_size"] == "normal")
        self.assertEqual("".join(chunks), raw)

    def test_many_stories(self):
        sample = issue()
        sample["desk"] = "ai"
        sample["stories"] *= 35
        messages = feishu.cards(sample)
        self.assertGreater(len(messages), 1)
        self.assertEqual(sum(el["tag"] == "button" for m in messages
                             for el in m["card"]["body"]["elements"]), 35)


class DeliveryTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.home = self.enterContext(patch.object(Path, "home", return_value=Path(temp)))
        self.enterContext(patch.object(feishu.time, "sleep"))
        self.env = {"FEISHU_WEBHOOK_URL": "https://open.feishu.cn/open-apis/bot/v2/hook/fixture-id"}
        self.getenv = self.enterContext(patch.object(feishu.os, "getenv", side_effect=self.env.get))
        transport = self.enterContext(patch.object(feishu.http.client, "HTTPSConnection"))
        self.connection = transport.return_value
        self.response = self.connection.getresponse.return_value
        self.response.status = 200
        self.response.read.return_value = b'{"code":0}'
        self.messages = feishu.cards(issue())

    def test_dry_run_does_not_touch_environment_ledger_or_network(self):
        for confirm in (None, False, "true", 1):
            kwargs = {} if confirm is None else {"confirm": confirm}
            self.assertEqual(feishu.deliver(self.messages, **kwargs),
                             {"dry_run": True, "total": 1, "sent": 0, "skipped": 0})
        self.getenv.assert_not_called()
        self.home.assert_not_called()
        self.connection.request.assert_not_called()

    def test_validate_destination_before_sending(self):
        for url in ("", "https://example.com/open-apis/bot/v2/hook/fixture-id",
                    self.env["FEISHU_WEBHOOK_URL"] + "?redirect=1",
                    self.env["FEISHU_WEBHOOK_URL"].replace("https:", "http:")):
            self.env["FEISHU_WEBHOOK_URL"] = url
            with self.assertRaises(ValueError) as exc:
                feishu.deliver(self.messages, confirm=True)
            self.assertNotIn("fixture-id", str(exc.exception))
        self.connection.request.assert_not_called()

    def test_signature_and_deduplication(self):
        self.env["FEISHU_SIGN_SECRET"] = "fixture-key"
        with patch.object(feishu.time, "time", return_value=1700000000):
            self.assertEqual(feishu.deliver(self.messages * 2, confirm=True)["sent"], 1)
        self.assertEqual(feishu.deliver(self.messages, confirm=True)["skipped"], 1)
        self.connection.request.assert_called_once()
        request = self.connection.request.call_args
        self.assertEqual(request.args, ("POST", "/open-apis/bot/v2/hook/fixture-id"))
        body = json.loads(request.kwargs["body"])
        self.assertEqual(body["timestamp"], "1700000000")
        self.assertEqual(body["sign"], "GrkABlZp1cGVoqjHsv9NJZupGdcU3ukSoriRtm9o62Q=")
        self.assertNotIn("sign", self.messages[0])

    def test_ambiguous_failures_are_not_retried(self):
        for i, failure in enumerate(("redirect", "timeout", "invalid", "wrong_type")):
            messages = feishu.cards(issue(str(i)))
            self.response.status = 302 if failure == "redirect" else 200
            self.response.read.return_value = b'{"code":false}' if failure == "wrong_type" else b"invalid"
            self.connection.request.side_effect = TimeoutError("fixture-id") if failure == "timeout" else None
            for attempt in range(2):
                with self.subTest(failure=failure, attempt=attempt), self.assertRaises(RuntimeError) as exc:
                    feishu.deliver(messages, confirm=True)
                self.assertNotIn("fixture-id", str(exc.exception))
            self.assertEqual(self.connection.request.call_count, i + 1)

    def test_partial_rejection_stops_batch_and_skips_success_on_manual_retry(self):
        messages = self.messages + feishu.cards(issue("2")) + feishu.cards(issue("3"))
        self.response.read.side_effect = [b'{"code":0}', b'{"code":19021,"msg":"fixture-id"}',
                                          b'{"code":0}', b'{"code":0}']
        with self.assertRaises(RuntimeError) as exc:
            feishu.deliver(messages, confirm=True)
        self.assertNotIn("fixture-id", str(exc.exception))
        self.assertEqual(self.connection.request.call_count, 2)
        self.assertEqual(feishu.deliver(messages, confirm=True),
                         {"dry_run": False, "total": 3, "sent": 2, "skipped": 1})
