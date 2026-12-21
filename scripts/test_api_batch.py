import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import api_batch_gate as gate
import change_journal as cj
from test_api_batch_gate import mock_client_receipt, prewrite_fixture, setup, task_for, write_fixture


SCRIPT = Path(__file__).with_name("api_batch.py")


def next_step(root, *args, code=0):
    done = subprocess.run([sys.executable, "-B", str(SCRIPT), "next", "--batch", str(root), *map(str, args)],
                          capture_output=True, encoding="utf-8", timeout=30)
    if done.returncode != code:
        raise AssertionError(done.stdout + done.stderr)
    return json.loads(done.stdout)


class BatchEntryTests(unittest.TestCase):
    def test_external_receipt_blocks_restarting_prewrite_and_sending(self):
        with tempfile.TemporaryDirectory() as tmp:
            batch = Path(tmp)
            plan, frozen, ledger = setup(batch)
            gate.stage(ledger, plan, frozen)
            gate.save_new(batch / "created-receipts.json", {"q2": {"card_id": "created-id"}})
            before = ledger.read_bytes()
            result = next_step(batch, code=2)
            self.assertEqual(result["stage"], "reconcile_external_creates")
            self.assertEqual(result["read_only_keys"], ["q2"])
            self.assertFalse(result["eligible_planned_keys"])
            self.assertNotIn("argv", result["next"])
            with self.assertRaisesRegex(ValueError, "external_creates_require_readback"):
                gate.authorize(ledger, gate.read(ledger), "q1")
            self.assertEqual(ledger.read_bytes(), before)

    def test_plan_and_freeze_are_ordered_and_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(next_step(root)["stage"], "plan")
            self.assertEqual(list(root.iterdir()), [])
            _, frozen, ledger = setup(root)
            frozen.unlink()
            before = ledger.read_bytes()
            result = next_step(root)
            self.assertEqual(result["stage"], "freeze")
            self.assertEqual(result["next"]["argv"][3], "freeze")
            self.assertEqual(ledger.read_bytes(), before)
            self.assertFalse(frozen.exists())
            self.assertFalse(gate.gate_dir(ledger).exists())

    def test_word_mislabeled_as_non_docx_is_not_given_stage_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, _, ledger = setup(root, word=True)
            result = next_step(root, code=2)
            self.assertIn("word_origin_requires", result["reason"])
            self.assertNotIn("argv", result["next"])
            self.assertFalse(gate.gate_dir(ledger).exists())

    def test_g4_handoff_unknown_write_and_subset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan, frozen, ledger = setup(root, legacy=True)
            before = ledger.read_bytes()
            result = next_step(root)
            self.assertEqual(result["stage"], "stage")
            self.assertEqual(result["eligible_planned_keys"], [])
            self.assertFalse(gate.gate_dir(ledger).exists())
            home = gate.stage(ledger, plan, frozen)
            self.assertEqual(next_step(root)["stage"], "pilot_capture")
            self.assertEqual(ledger.read_bytes(), before)
            with patch("check_txt_visual.evidence_queue", return_value=([], "a" * 64, None, "b" * 64)), patch(
                "check_txt_visual.verify_review"
            ):
                proof = root / "synthetic-pilot.json"
                gate.save_new(proof, {})
                gate.approve_local(ledger, home / "report.json", proof)
            waiting = next_step(root)
            self.assertEqual(waiting["stage"], "prewrite_capture")
            self.assertEqual(waiting["eligible_planned_keys"], [])
            self.enterContext(prewrite_fixture(ledger))
            result = next_step(root)
            self.assertEqual(result["stage"], "pilot_write")
            self.assertIn("127.0.0.1", result["prewrite_preview_url"])
            self.assertEqual(result["eligible_planned_keys"], ["q1"])
            self.assertEqual(result["write_authorization"], "not_checked")
            self.assertNotIn("argv", result["next"])
            with task_for(ledger) as task:
                write_fixture(task, "q1")
            result = next_step(root)
            self.assertEqual(result["stage"], "preview_capture")
            self.assertIn("--expansion-pilot", result["next"]["argv"])
            self.assertEqual(next_step(root, "--pilot-review-mode", "client")["stage"], "client_review")
            self.assertFalse(result["optional_subset"]["guarded_delivery"])
            self.assertEqual(result["optional_subset"]["keys"], ["q1"])
            native = root / "native-pilot-review.json"
            gate.save_new(native, mock_client_receipt(root))
            self.assertEqual(next_step(root, "--pilot-review-mode", "client")["stage"], "record_client")
            gate.approve_client(ledger, native)
            result = next_step(root)
            self.assertEqual(result["stage"], "expand")
            self.assertEqual(result["eligible_planned_keys"], ["q2"])
            cj.mutate(ledger, "begin", key="q2")
            old = {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}
            result = next_step(root)
            self.assertEqual(result["stage"], "reconcile_get")
            self.assertEqual(result["unbound_unknown_keys"], ["q2"])
            self.assertEqual(result["eligible_planned_keys"], [])
            self.assertNotIn("argv", result["next"])
            self.assertEqual(old, {path: path.read_bytes() for path in root.rglob("*") if path.is_file()})

    def test_stop_marker_and_stale_source_do_not_produce_write_keys(self):
        from argparse import Namespace
        import api_batch
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan, frozen, ledger = setup(root)
            home = gate.stage(ledger, plan, frozen)
            gate.save_new(home / "local.json", {"binding_sha256": gate.file_sha(home / "binding.json")})
            lock, stop = root / "worker.lock", root / "write.stop"
            stop.touch()
            args = Namespace(batch=root, offline=True, media_manifest=None, width=375)
            result = {}
            with patch("write_guard.paths", return_value=(lock, stop)):
                api_batch.inspect(args, result)
            self.assertEqual(result["stage"], "write_stopped")
            self.assertEqual(result["eligible_planned_keys"], [])
            self.assertFalse(lock.exists())
            (root / "source.txt").write_text("changed", encoding="utf-8")
            result = next_step(root, code=2)
            self.assertEqual(result["reason"], "original_source_changed")
            self.assertEqual(result["eligible_planned_keys"], [])
