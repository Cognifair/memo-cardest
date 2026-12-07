import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from pathlib import Path

import change_journal as cj
import check_api_visual as gate
from check_txt_visual import GateError
from upload_task import UploadTask, WriteResult


def card(number, content):
    return dict(card_id=f"id-{number}", chapter_id="chapter", deck_id="deck",
                content=content, grammar_version=3)


class ApiVisualTests(unittest.TestCase):
    def test_verified_subset_preserves_full_scope_and_cannot_sign_delivery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger, reads, plan_path = (root / name for name in ("journal.json", "get.json", "plan.json"))
            bodies = [card(i, f"题{i}\n---\n答{i}") for i in (1, 2)]
            self.write(ledger, reads, [(f"q{i}", None, value) for i, value in enumerate(bodies, 1)])
            # Recover a legitimately unwritten first item using a clean fixture, not a production journal.
            data = cj.read_json(ledger)
            first = data["items"][0]
            pristine = cj.make_journal(dict(task_id="pristine", account_alias="mock",
                items=[dict(key="q1", operation="create", baseline=None,
                            expected=dict(bodies[0], card_id=None), source_material="non_docx")]))
            data["items"][0] = pristine["items"][0]
            cj.save(ledger, data)
            cj.save(reads, {"schema": 1, "cards": {"q2": bodies[1]}})
            plan = dict(schema=1, cards=[dict(card=i, key=f"q{i}", chapter=gate.CHAPTER,
                        source_ref=f"题{i}", front=[f"题{i}"], back=[f"答{i}"]) for i in (1, 2)])
            cj.save(plan_path, plan)
            with self.assertRaisesRegex(GateError, "必须覆盖"):
                gate.prepare(plan, [ledger], reads)
            before = ledger.read_bytes()
            with patch("check_txt_visual.main", return_value=({"status": "awaiting_visual_review",
                       "queue": [{"card": 1}]}, 3)):
                args = SimpleNamespace(command="capture", plan=plan_path, journal=[ledger],
                                       snapshots=reads, output=root / "capture", verified_subset=True)
                captured, _ = gate.main(args)
            self.assertEqual((captured["scoped_cards"], captured["total_batch_cards"]), (1, 2))
            self.assertEqual(captured["queue"][0]["original_card"], 2)
            self.assertNotIn(first["expected"]["content"], args.txt.read_text(encoding="utf-8"))
            args.command, args.review = "verify", root / "review.json"
            cj.save(args.review, {k: v for k, v in captured.items() if k.startswith("api_")})
            with patch("check_txt_visual.main", return_value=({"status": "pass"}, 0)), \
                 patch("api_batch_gate.retain_delivery") as retain:
                verified, code = gate.main(args)
            retain.assert_not_called()
            self.assertEqual((verified["status"], code, verified["guarded_delivery"]), ("subset_reviewed", 3, False))
            self.assertEqual(before, ledger.read_bytes())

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
            dict(key=key, operation="create" if baseline is None else "update",
                 baseline=None if baseline is None else dict(baseline, revision=7),
                 expected={**actual, "card_id": actual["card_id"] if baseline else None}, source_material="non_docx")
            for key, baseline, actual in items]))
        # Builds legacy readback fixtures; gate behavior is covered independently.
        with patch("api_batch_gate.authorize"), UploadTask.open(path, registry=path.parent / "registry", allow_custom_registry=True) as task:
            for key, baseline, actual in items:
                task.execute_write(key, lambda: None, lambda _: WriteResult("confirmed", actual["card_id"]),
                                   fetch_baseline=(lambda d, c: dict(baseline, revision=7)) if baseline else None)
                task.verify(key, lambda: actual, visual_snapshots=reads)


if __name__ == "__main__":
    unittest.main()
