import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from briefcast import issue
from briefcast.__main__ import execute, parser

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "hardware.json"


def live():
    doc=issue.load(DEMO)
    doc["mode"]="live"
    for st in doc["stories"]:
        for src in st["sources"]:
            src.update(kind="primary",locator="价格段第 2 行",published="2026-01-02T23:40:00Z",
                       observed="2026-01-02T23:58:00Z")
    return doc


class IssueTest(unittest.TestCase):
    def setUp(self):
        self.doc=live()
        self.story=self.doc["stories"][0]
        self.src=self.story["sources"][0]

    def test_live_and_replay(self):
        issue.validate(self.doc)
        self.src["observed"]=self.doc["cutoff"]
        with self.assertRaises(ValueError):
            issue.validate(self.doc)
        self.doc["mode"]="historical"
        issue.validate(self.doc)
        self.src["published"]=self.doc["cutoff"]
        with self.assertRaises(ValueError):
            issue.validate(self.doc)

    def test_offsets_and_controls(self):
        for t in ("2026-01-02", "2026-01-02T10:12:13-00:00","2026-01-02T10:12:13","2026-01-02T10:12:13+08:63"):
            with self.assertRaises(ValueError):
                issue.instant(t)
        self.doc["title"]="错误\u202e标题"
        with self.assertRaises(ValueError):
            issue.validate(self.doc)

    def test_provenance_is_mandatory_outside_demo(self):
        self.src["kind"]="background"
        with self.assertRaisesRegex(ValueError,"原件"):
            issue.validate(self.doc)
        self.src.pop("kind")
        with self.assertRaisesRegex(ValueError,"字段"):
            issue.validate(self.doc)
        self.doc["mode"]="demo"
        with self.assertRaises(ValueError):
            issue.validate(self.doc)

    def test_urls_and_duplicate_ids(self):
        for url in ("http://example.org/", "https://example.org/?auth=1", "https://a@example.org/a",
                    "https://example.local/a","https://example.org/%0a","https://example.org/foo%3Fbar"):
            with self.assertRaises(ValueError):
                issue.link(url)
        self.doc["stories"][1]["id"]=self.story["id"]
        with self.assertRaises(ValueError):
            issue.validate(self.doc)

    def test_chart(self):
        for invalid in (True,-1,"20",float("nan"),float("inf"),None):
            self.story["visual"]["items"][0]["value"]=invalid
            with self.assertRaises(ValueError):
                issue.validate(self.doc)

    def test_public_staging(self):
        with self.assertRaises(ValueError):
            issue.feed(self.doc,published="2026-01-02T09:10:00Z")
        rows=issue.feed(self.doc,published="2026-01-03T09:10:00Z")
        self.assertTrue(all(not row['approved'] and 'locator' not in row for row in rows))
        sample=issue.feed(issue.load(DEMO),published="2026-01-03T09:10:00Z",approved=True)
        self.assertTrue(all(row["title"].startswith("虚构") and row["approved"] for row in sample))

    def test_cli_no_overwrite_no_implicit_send(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/"output.json"
            args=parser().parse_args(["feishu",str(DEMO),"--out",str(path)])
            with patch("briefcast.feishu.deliver",return_value={"sent":0}) as delivery:
                execute(args)
                cards=json.loads(path.read_text(encoding="utf-8"))
                delivery.assert_called_once_with(cards,confirm=False)
                self.assertIn("虚构",cards[0]["card"]["header"]["title"]["content"])
                with self.assertRaises(FileExistsError):
                    execute(args)
                self.assertEqual(delivery.call_count,1)
            path.write_text('{"a":1,"a":2}',encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"重复"):
                issue.load(path)


class PublicationIdentityTests(unittest.TestCase):
    def test_live_dateline(self):
        doc = live()
        for day in ("2026-01-01", "2026-01-02", "2026-01-05"):
            doc["date"] = day
            with self.assertRaises(ValueError):
                issue.validate(doc)
        doc["date"] = "2026-01-04"
        issue.validate(doc)  # night close, next morning's publication

    def test_same_evidence_may_use_a_second_locator_but_not_two_publication_times(self):
        doc = live()
        first, second = doc["stories"][:2]
        ref = first["sources"][0]
        second["sources"] = [dict(ref, locator="另一段")]
        issue.validate(doc)
        second["sources"][0]["published"] = "2026-01-01T23:40:00Z"
        with self.assertRaises(ValueError):
            issue.validate(doc)
        second["sources"] = [dict(ref, title="标题被无声修改")]
        with self.assertRaises(ValueError):
            issue.validate(doc)

    def test_feed_ids_are_unambiguous_and_safe_for_subscriptions(self):
        doc = live()
        ids = set()
        for issue_id, story_id in (("ai.20260103","models"),("ai","20260103.models"),("a"*48,"b"*48)):
            doc["id"] = issue_id
            doc["stories"][0]["id"] = story_id
            for mode in ("live","historical"):
                doc["mode"] = mode
                key = issue.feed(doc,published="2026-01-03T09:10:00Z")[0]["id"]
                self.assertRegex(key, r"^[a-zA-Z0-9._:-]{1,128}$")
                self.assertNotIn(key, ids)
                ids.add(key)

