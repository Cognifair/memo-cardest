"""Offline exact-copy routing and negative cases."""
from pathlib import Path
import tempfile
import unittest

import change_journal as cj
import copy_batch as cb
from test_api_batch import next_step
from upload_task import UploadTask, WriteResult
from upload_example import upload_copies


class CopyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "journal.json"
        self.ids = []
        self.reads = []
        self.source = dict(deck_id="d", chapter_id="old", grammar_version=3,
                           content="Q\n---\n[Pic#ID/img]", media_sha256=["a"*64])
        self.change = {}

    def fetch_source(self, deck, cid):
        return dict(self.source, card_id=cid)

    def fetch_chapter(self, deck, chapter):
        return dict(deck_id=deck, chapter_id=chapter, chapter_name="复习",
                    count=len(self.ids), card_ids=self.ids)

    def create_copy(self, expected):
        self.assertEqual(len(self.ids), len(self.reads))
        self.assertEqual(expected["content"], self.source["content"])
        self.ids.append("new" + str(len(self.ids)))
        return self.ids[-1]

    def classify(self, cid):
        return WriteResult("confirmed", cid)

    def fetch_copy(self, deck, cid):
        self.reads.append(cid)
        return {**self.source, "chapter_id": "target", "card_id": cid, **self.change}

    def freeze(self, n=2):
        return cb.freeze(self.path, task_id="t", account_alias="mock", deck_id="d",
                         chapter_id="target", chapter_name="复习", fetch_source=self.fetch_source,
                         selection=[(str(i), "old", "src"+str(i)) for i in range(n)])

    def approve(self, scope, authorized=True):
        cb.approve(self.path, scope, write_authorized=authorized, fetch_chapter=self.fetch_chapter)

    def run_upload(self):
        with UploadTask.open(self.path, registry=self.root/"reg", allow_custom_registry=True,
                             session_id="mock") as task:
            return upload_copies(task, task.snapshot(), self)

    def test_copy_and_chapter(self):
        scope = self.freeze()
        self.assertEqual(next_step(self.root)["stage"], "copy_confirmation")
        self.approve(scope)
        self.assertEqual(next_step(self.root)["stage"], "copy_pilot")
        self.assertTrue(self.run_upload()["all_verified"])
        self.assertEqual(self.reads, self.ids)
        self.assertEqual(next_step(self.root)["stage"], "delivered")
        self.ids.reverse()
        with self.assertRaisesRegex(cj.JournalError, "order"):
            cb.audit(self.path, self.fetch_chapter)
        self.assertEqual(next_step(self.root)["stage"], "copy_chapter")
        self.ids.append("extra")
        with self.assertRaisesRegex(cj.JournalError, "membership"):
            cb.audit(self.path, self.fetch_chapter)

    def test_196_legacy_sources(self):
        cj.save(self.root/"prewrite-review.json", {"schema": 1})
        self.approve(self.freeze(196))
        self.assertEqual(next_step(self.root)["eligible_planned_keys"], ["0"])
        # Exercise the same journal transitions in memory, avoiding 588 durable fsyncs.
        state = cj.read_json(self.path)
        for i in range(196):
            key = str(i)
            cj.apply(state, "begin", key)
            cid = "copy"+key
            self.ids.append(cid)
            cj.apply(state, "receipt", key, card_id=cid)
            cj.apply(state, "verify", key, actual=self.fetch_copy("d", cid))
        cj.save(self.path, state)
        self.assertEqual(cb.audit(self.path, self.fetch_chapter)["count"], 196)
        self.assertEqual(len(set(self.reads)), 196)
        self.assertEqual(next_step(self.root)["stage"], "delivered")

    def test_scope_and_authorization(self):
        scope = self.freeze()
        with self.assertRaises(cj.JournalError):
            self.approve(scope, False)
        for field in ["count", "chapter_id", "chapter_name", "identity"]:
            with self.assertRaises(cj.JournalError):
                self.approve(dict(scope, **{field: "other"}))
        with self.assertRaises(cj.JournalError):
            cj.mutate(self.path, "begin", "0", fetch_baseline=self.fetch_source)
        self.approve(scope)
        with self.assertRaisesRegex(cj.JournalError, "previous"):
            cj.mutate(self.path, "begin", "1", fetch_baseline=self.fetch_source)

    def test_source_changed(self):
        self.approve(self.freeze())
        self.source["content"] += "!"
        with self.assertRaisesRegex(cj.JournalError, "source_changed"):
            self.run_upload()
        self.assertFalse(self.ids)

    def test_edit_and_mixed_rejected(self):
        self.freeze()
        state = cj.read_json(self.path)
        state["items"][0]["expected"]["content"] += "!"
        with self.assertRaisesRegex(cj.JournalError, "requires_g4"):
            cj.validate_journal(state)
        state["items"][0].update(operation="create", baseline=None, source_material="non_docx")
        with self.assertRaisesRegex(cj.JournalError, "mixed"):
            cj.validate_journal(state)

    def test_media_mismatch_blocks_expansion(self):
        self.approve(self.freeze())
        self.change = {"media_sha256": ["b"*64]}
        self.assertFalse(self.run_upload()["all_verified"])
        self.assertEqual(next_step(self.root, code=2)["item_status"], "mismatch")
        self.assertEqual(self.ids, ["new0"])

    def test_body_mismatch_blocks_expansion(self):
        self.approve(self.freeze())
        self.change = {"content": "wrong", "media_sha256": []}
        self.assertFalse(self.run_upload()["all_verified"])
        self.assertEqual(self.ids, ["new0"])

