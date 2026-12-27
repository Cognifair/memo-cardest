"""Synthetic source records. No account access or reviewer signatures."""
from argparse import Namespace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import txt_batch as batch


class TxtBatchTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.args = Namespace(batch=self.root, txt=None, review=None, report=None, width=None)
        self.route = dict(sync="off", delivery="txt-file", delivery_evidence="我自己导", member="free", char_limit=1800,
                          style="designer", source_review="plain text, no diagrams",
                          design_ref="word.md", docs={"tutuji": "2026-12-01"}, txt_transport="plain")
        self.chapters = dict(task_id="example", source_material="lesson", split_mode="explicit",
                             evidence="one chapter", chapters=["词表"])
        self.plan = dict(schema=1, cards=[dict(card=1, chapter="词表", source_ref="line 1",
                                              front=["cloud"], back=["云"])])
        self.txt = self.root / "final.txt"

    def save(self, name, data):
        raw = json.dumps(data).encode()
        (self.root / name).write_bytes(raw)
        return batch.visual.digest(raw)

    def step(self):
        self.save("delivery-route.json", self.route)
        result = batch.inspect(self.args)
        self.assertFalse(result["delivery_ready"])
        self.assertEqual(result["write_authorization"], "not_checked")
        return result["next"]

    def test_resume_cannot_skip_earlier_evidence_or_accept_changed_plan(self):
        self.txt.write_bytes("牌组名称：test\n牌组简介：\n### 词表\ncloud\n---\n云\n===\n".encode())
        self.route["sync"] = "needs_consent"
        self.assertEqual(self.step(), "sync")
        self.route["sync"] = "off"
        self.assertEqual(self.step(), "chapter_plan")
        self.save("chapter_plan.json", dict(self.chapters, split_mode="unresolved"))
        self.assertEqual(self.step(), "chapter_plan")
        self.save("chapter_plan.json", self.chapters)
        self.route.pop("docs")
        self.assertEqual(self.step(), "docs")
        self.route["docs"] = dict(tutuji="2026-12-01")
        self.assertEqual(self.step(), "plan")
        self.route["plan_sha256"] = self.save("visual-plan.json", self.plan)
        self.assertEqual(self.step(), "capture")
        self.txt.write_bytes(self.txt.read_bytes() + b"a\n---\nb\n===\n")
        self.assertEqual(self.step(), "fix_structure")
        self.plan["cards"][0]["back"] = ["other"]
        self.save("visual-plan.json", self.plan)
        self.assertEqual(self.step(), "plan")
        self.assertFalse((self.root / "review.json").exists())

    def test_do_not_misroute_edits_or_media_to_new_plain_txt(self):
        self.route.update(operation="edit", delivery="txt-script")
        self.assertEqual(self.step(), "excel")
        self.route.update(operation="new", txt_transport="apkg")
        self.save("chapter_plan.json", self.chapters)
        self.route["plan_sha256"] = self.save("visual-plan.json", self.plan)
        self.txt.write_bytes(b"not a filled draft")
        self.assertEqual(self.step(), "apkg")
        self.route["delivery"] = "openapi"
        self.assertEqual(self.step(), "openapi")

    def test_file_only_without_explicit_answer_stays_at_route(self):
        self.route.pop("delivery_evidence")
        self.assertEqual(self.step(), "route")
