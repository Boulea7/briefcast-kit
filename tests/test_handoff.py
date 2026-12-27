import unittest
import tempfile
from pathlib import Path
from briefcast import handoff as h


def sample():
    stop = "2026-01-03T00:00:00Z"
    item = dict(id="abc", title="台架测试", url="https://lab.example/series", binding="exact",
                metadata=dict(published="2026-01-02T12:09:10Z", observed_at="2026-01-02T12:11:01Z",
                              available_at="2026-01-02T12:12:00Z", src="wire", cutoff=stop),
                missing_context=[2], selection=dict(id="abc",core=[1],mechanism=[],limit=[3]),
                paragraphs=[dict(n=1,text="测试持续8小时，未记录到错误。"),dict(n=3,text="仅台架环境。")],
                count=3, evidence_id="a1", original_id="b1", flags=["replay"], match=None)
    item["witness"] = dict(desk="hardware", origin="primary", source="wire", family="wire", id="a1",
                           published=item["metadata"]["published"], observed="2026-01-02T12:10:00Z",
                           recorded="2026-01-02T12:11:00Z", channel="archive", mode="captured",
                           title=item["title"], url=item["url"])
    return dict(documents=[item], cutoff=stop, review_only=True, view="archive")


def plan(mode="demo", review=None):
    review = sample() if review is None else review
    job = h.packet(review,"hardware",mode,"2026-01-03")
    reply = dict(batch=job["batch"], stories=[dict(
        title="台架跑了8小时", spoken="样片跑了8小时没报错，这次只测了台架。", detail="这次仅做台架测试。",
        items=[["样片","8小时"],["范围","台架"]], refs=[["D1",1,3]])])
    return review,job,reply


class Handoff(unittest.TestCase):
    def test_cross_document_leak(self):
        refs = [{"ref": "D1", "rows": [[1, "仅供实验室研究使用。"]]}]
        docs = {"D1": (dict(ref="D1",paragraphs={1:"仅供实验室研究使用。"}),{}),
                "D2": (dict(ref="D2",paragraphs={1:"样片尚未通过整机认证。",2:"仅供实验室研究使用。"}),{})}
        with self.assertRaisesRegex(ValueError, "uncited passage"):
            h.check_cross_copy(refs,docs,"硬盘样机未通过整机认证。")
        h.check_cross_copy(refs,docs,"仅供实验室研究使用。")
        docs["D1"][0]["paragraphs"][3] = "only available in a private preview"
        with self.assertRaisesRegex(ValueError, "uncited passage"):
            h.check_cross_copy(refs,docs,"only available in a private preview")
        refs[0]["rows"].append([3, "only available in a private preview"])
        h.check_cross_copy(refs,docs,"only available in a private preview")

    def test_batch_is_in_the_template(self):
        _, job, _ = plan()
        self.assertIn(job["batch"],h.request(job).splitlines()[1])

    def test_units_limits_and_background(self):
        story=dict(title="比旧版多5 kW",spoken="A 快20%，B 快5%。预计提升5个百分点。",
                   detail="降至20%。",items=[["新价","1,259元"],["容量","512 GB"]])
        passages=[dict(ref="D1",kind="primary",rows=[[1,"在台架上最高多5 W，A 快5%，B 快20%。"],
                                                   [3,"容量512GB，尚未上市。"]]),
                  dict(ref="D2",kind="background",rows=[[2,"传闻1,259元，快20%。"]])]
        r=h.inspect_copy(story,passages)
        self.assertIn(["D1",1,"最高"],r["qualifiers_to_check"])
        self.assertIn(["D1",3,"尚未"],r["qualifiers_to_check"])
        seg=r["segments"]
        self.assertIn("check_unit_or_omission",seg[0]["warnings"])
        self.assertIn("check_number_assignment",seg[1]["warnings"])
        self.assertIn("multiple_rows",seg[1]["warnings"])
        self.assertIn("check_unit_or_omission",seg[2]["warnings"])
        self.assertIn("background_only",seg[-2]["warnings"])
        self.assertEqual(seg[-1]["numbers"][0]["candidates"],[["D1",3]])
        self.assertEqual(seg[-1]["warnings"],[])
        self.assertNotEqual(h.number_tokens("1,259元"), h.number_tokens("1元、259元"))

    def test_duplicate_key_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"reply.json"
            p.write_text('{"batch": "a", "batch":"b"}')
            with self.assertRaises(ValueError):
                h.read(p)

    def test_demo(self):
        review,job,reply = plan()
        script, audit, token = h.review_plan(review,job,reply)
        self.assertTrue(audit["review_only"])
        self.assertEqual(script["mode"],"demo")
        self.assertEqual(token,h.digest(audit))
        self.assertNotIn("https://",h.request(job))
        self.assertEqual(audit["checks"][0]["sources"][0]["missing_context"], [2])
        reply["stories"][0]["title"]="试验台上测样机"
        self.assertNotEqual(h.review_plan(review,job,reply)[2], token)

    def test_stale_or_misbound(self):
        for edit in [dict(available_at="2026-01-03T00:00:00Z"),dict(published="2026-01-03T00:00:01Z"),
                     dict(cutoff="2026-01-03T01:00:00Z")]:
            review=sample()
            review["documents"][0]["metadata"].update(edit)
            with self.assertRaises(ValueError):
                plan(review=review)
        review,job,reply=plan()
        review["documents"][0]["paragraphs"][0]["text"]="更改的原文。"
        with self.assertRaises(ValueError):
            h.review_plan(review,job,reply)

    def test_omit_limit_or_invent_number(self):
        for edit in [dict(refs=[["D1",1]]),dict(refs=[["D1",3]]),dict(refs=[["D1",1,2,3]]),
                     dict(refs=[["D1",True,3]]),dict(refs=[["D2",1,3]]),
                     dict(title="24小时"),dict(items=[["样品","8%"],["条件","台架"]])]:
            r,j,a=plan()
            a["stories"][0].update(edit)
            with self.assertRaises(ValueError):
                h.review_plan(r,j,a)

    def test_no_unassigned_urls(self):
        r,j,a=plan()
        a["stories"][0]["sources"]=["https://else.example/1"]
        with self.assertRaises(ValueError):
            h.review_plan(r,j,a)
        with self.assertRaises(ValueError):
            h.review_plan(r,j,dict(a,batch="other"))

    def test_archive_does_not_become_live(self):
        for mode in ("historical","live"):
            with self.assertRaises(ValueError):
                plan(mode=mode)
        r=sample()
        r["documents"][0]["url"]="https://example.edu/report"
        r["documents"][0]["witness"]["url"]="https://example.edu/report"
        with self.assertRaises(ValueError):
            plan("live",r)
        r["view"]="live"
        with self.assertRaises(ValueError):
            plan("live",r)
        r["documents"][0]["flags"]=[]
        with self.assertRaises(ValueError):
            plan("live",r)
        r["documents"][0]["witness"]["channel"]="fetch"
        edition, *_=h.review_plan(*plan("live",r))
        self.assertEqual(edition["stories"][0]["sources"][0]["observed"], "2026-01-02T12:12:00Z")
        self.assertEqual(edition["stories"][0]["sources"][0]["kind"], "primary")

    def test_no_upgrade(self):
        for origin in ("community", "retail", "aggregator"):
            r=sample()
            r["documents"][0]["witness"]["origin"]=origin
            with self.assertRaises(ValueError):
                h.review_plan(*plan("demo",r))
        r=sample()
        r["documents"][0]["flags"].append("repost")
        with self.assertRaises(ValueError):
            h.review_plan(*plan("demo",r))

    def test_match_clocks_and_metadata(self):
        r=sample()
        d=r["documents"][0]
        d.update(binding="separate", match=dict(evidence_id="a1",original_id="b1",title=d["title"],
                url=d["url"],checked=True,checked_at="2026-01-02T12:15:00Z"))
        h.review_plan(*plan("demo",r))
        d["match"]["checked_at"]=r["cutoff"]
        with self.assertRaises(ValueError):
            plan("demo",r)
        for edit in [dict(desk="ai"),dict(title="别的报道"),dict(id="mixup"),dict(mode="backfill")]:
            r=sample()
            r["documents"][0]["witness"].update(edit)
            with self.assertRaises(ValueError):
                plan("demo",r)

    def test_old_lead_and_duplicates(self):
        r=sample()
        r["documents"][0]["metadata"]["published"]="2025-12-31T12:00:00Z"
        r["documents"][0]["witness"]["published"]="2025-12-31T12:00:00Z"
        with self.assertRaises(ValueError):
            h.review_plan(*plan("demo",r))
        r,j,a=plan()
        a["stories"]*=2
        with self.assertRaises(ValueError):
            h.review_plan(r,j,a)
