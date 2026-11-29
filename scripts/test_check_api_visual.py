import tempfile
import unittest
from pathlib import Path

import change_journal as cj
import check_api_visual as gate
from check_txt_visual import GateError
from upload_task import UploadTask, WriteResult


def card(number, content):
    return dict(card_id=f"id-{number}", chapter_id="chapter", deck_id="deck",
                content=content, grammar_version=3)


class ApiVisualTests(unittest.TestCase):
    def test_original_readback_repair_and_whole_batch_reverification(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            original, repair, reads = (root / n for n in ("origin.json", "repair.json", "get.json"))
            baseline = card(1, "第 1 题\n---\n[E##\\bad]")
            unchanged = card(2, "第 2 题\n---\n答案")
            fixed = card(1, "第 1 题\n---\n[E##a===b]")
            plan = {"schema": 1, "cards": [
                dict(card=1, key="q1", source_ref="source 1", chapter=gate.CHAPTER, front=["第 1 题"], back=["[E##a===b]"]),
                dict(card=2, key="q2", source_ref="source 2", chapter=gate.CHAPTER, front=["第 2 题"], back=["答案"]),
            ]}
            self.write(original, reads, [("q1", None, baseline), ("q2", None, unchanged)])
            # A correct GET does not prove a good render; the exact bad source is preserved.
            raw, _, _ = gate.prepare(plan, [original], reads)
            self.assertIn(b"[E##\\bad]", raw)
            self.write(repair, reads, [("q1", baseline, fixed)])
            with self.assertRaisesRegex(GateError, "全批"):
                gate.prepare(plan, [original, repair], reads)
            with self.assertRaisesRegex(GateError, "目标或顺序"):
                gate.prepare(plan, [repair], reads)
            with UploadTask.open(original, registry=root / "registry", allow_custom_registry=True) as task:
                self.assertEqual(task.verify("q2", lambda: unchanged, visual_snapshots=reads), "verified")
            raw, basis, mapping = gate.prepare(plan, [original, repair], reads)
            self.assertIn(b"[E##a===b]", raw)
            self.assertNotIn(b"[E##\\bad]", raw)
            self.assertEqual([item["card_id"] for item in mapping], ["id-1", "id-2"])
            self.assertEqual(len(basis["api_journal_sha256"]), 64)
            manipulated = cj.read_json(reads)
            manipulated["cards"]["q2"]["content"] += "\n"
            cj.save(reads, manipulated)
            with self.assertRaisesRegex(GateError, "快照与本次回读记录不一致"):
                gate.prepare(plan, [original, repair], reads)

    @staticmethod
    def write(path, reads, items):
        cj.mutate(path, "init", plan=dict(task_id=path.stem, account_alias="mock", items=[
            dict(key=key, operation="create" if baseline is None else "update", baseline=baseline,
                 expected={**actual, "card_id": actual["card_id"] if baseline else None}, source_material="non_docx")
            for key, baseline, actual in items]))
        with UploadTask.open(path, registry=path.parent / "registry", allow_custom_registry=True) as task:
            for key, _, actual in items:
                task.execute_write(key, lambda: None, lambda _: WriteResult("confirmed", actual["card_id"]))
                task.verify(key, lambda: actual, visual_snapshots=reads)


if __name__ == "__main__":
    unittest.main()
