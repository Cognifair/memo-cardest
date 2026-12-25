import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from web_readback import Export, persist, txt_result
from bulk_edit_xlsx import Card
from bulk_edit import compare_export
from types import SimpleNamespace


class WebReadbackTests(unittest.TestCase):
    def test_repeated_body_chapter_drift_and_uncertain_identity(self):
        old = Export("### intro\nold")
        batch = Export("### q\nA\n===\nB")
        exact = Export("### intro\nold\n### q\nA\n===\nB")
        changed = Export("### intro\nold\n### q\nA\n### moved\nB")
        self.assertTrue(txt_result(old,exact,batch)[0]["verified"])
        self.assertEqual(txt_result(old,changed,batch)[1], {"2":"B"})
        self.assertEqual(txt_result(["X"],["X","X"],["X"])[0]["reason"],"ambiguous")
        self.assertFalse(txt_result(["old"],["other","A","B"],batch)[0]["verified"])

    def test_only_exception_is_projected_no_full_recheck(self):
        with TemporaryDirectory() as tmp:
            batch = Path(tmp) / "batch"
            report, changes = txt_result([], ["good","changed\n---\nnew"],["good","expected"])
            path = Path(persist(None,"txt",report,[],changes,batch))
            self.assertFalse(json.loads(path.read_bytes())["verified"])
            self.assertNotIn("good", path.with_name("exceptions.txt").read_text(encoding="utf8"))
            plan = json.loads(path.with_name("plan.json").read_bytes())
            self.assertTrue(plan["diagnostic_only"])
            self.assertEqual([row["key"] for row in plan["cards"]],["2"])
            before = [Card("a","chapter","A"), Card("b","chapter","B")]
            data = SimpleNamespace(after=before, manifest_sha="fixture")
            result = compare_export(batch, data, before)
            self.assertTrue(result["verified"])
            self.assertFalse(Path(result["readback_receipt"]).with_name("exceptions.txt").exists())
            result = compare_export(batch, data, [before[0],Card("b","chapter","B-")])
            self.assertEqual(result["visual_keys"],["b"])
            self.assertFalse(result["verified"])
