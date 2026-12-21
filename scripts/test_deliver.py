import argparse
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import deliver


class DeliverTests(unittest.TestCase):
    def test_rejects_missing_full_receipt_before_start_or_notification(self):
        with tempfile.TemporaryDirectory() as folder, patch("deliver.start_preview") as start, \
                patch("deliver.signal") as signal, redirect_stdout(io.StringIO()) as out:
            self.assertEqual(deliver.main(["api", "--journal", str(Path(folder) / "journal.json")]), 2)
            self.assertEqual(json.loads(out.getvalue())["status"], "blocked")
            start.assert_not_called()
            signal.assert_not_called()

    def test_txt_proof_uses_real_verifier_and_requires_success(self):
        args = argparse.Namespace(route="txt")
        with patch("deliver.visual.main", return_value=({"status": "awaiting_visual_review"}, 3)) as verify:
            with self.assertRaisesRegex(ValueError, "全量视觉"):
                deliver.evidence(args)
        self.assertEqual(verify.call_args.args[0].command, "verify")

    def test_handoff_failure_does_not_signal_completion_and_retry_reuses(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            txt, report = root / "final.txt", root / "report.json"
            txt.write_text("Q\n---\nA", encoding="utf-8")
            report.write_text("{}", encoding="utf-8")
            digest = deliver.gate.file_sha(txt)
            args = argparse.Namespace(route="txt", media_manifest=None)
            url = "http://127.0.0.1:12345/"
            with patch("deliver.evidence", return_value=(txt, digest, report, root, "proof", 1)), \
                    patch("deliver.signal", return_value="registered") as signal, \
                    patch("deliver.start_preview", side_effect=[ValueError("not ready"), (url, "nonce")]) as start, \
                    patch("deliver.reachable", return_value=True):
                self.assertEqual(deliver.deliver(args)[0]["status"], "handoff_pending")
                self.assertEqual(signal.call_args.args[0], "验收通过 · 待交接")
                self.assertFalse((root / "handoff.json").exists())
                ready, code = deliver.deliver(args)
                self.assertEqual(code, 0)
                self.assertIn(f"[打开检查平台]({url})", ready["final_message"])
                self.assertEqual((ready["status"], ready["chat_delivery"]), ("preview_ready", "pending"))
                self.assertEqual(signal.call_args.args[2]["url"], url)
                self.assertEqual(deliver.deliver(args)[0]["preview_url"], url)
                self.assertEqual(start.call_count, 2)
                txt.write_text("changed", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "最终稿已变化"):
                    deliver.deliver(args)
                self.assertEqual(start.call_count, 2)

    def test_rejects_non_loopback(self):
        with patch("deliver.http.client.HTTPConnection") as connect:
            self.assertFalse(deliver.reachable("http://127.0.0.1:80@evil.test/", "x", "y", "z"))
        connect.assert_not_called()

    def test_excel_binds_same_project_and_exact_workbook(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            txt, report = root / "preview.txt", root / "report.json"
            workbook, batch = root / "modified.xlsx", root / "batch.json"
            txt.write_text("Q\n---\nA", encoding="utf-8")
            report.write_text("{}", encoding="utf-8")
            workbook.write_bytes(b"mock finalized workbook")
            digest = deliver.gate.file_sha(txt)
            plan = {"schema": 1, "preview_sha256": digest, "modified_sha256": deliver.gate.file_sha(workbook),
                    "changed_card_ids": ["card_a"]}
            batch.write_text(json.dumps(plan), encoding="utf-8")
            args = argparse.Namespace(route="txt", media_manifest=None, purpose="xlsx-edit", bind_input=[batch, workbook])
            with patch("deliver.evidence", return_value=(txt, digest, report, root, "proof", 1)), \
                    patch("deliver.start_preview", return_value=("http://127.0.0.1:12345/", "nonce")) as start, \
                    patch("deliver.signal") as signal:
                result, code = deliver.deliver(args)
                self.assertEqual((code, result["status"], result["write_authorization"]),
                                 (0, "preview_ready", "not_checked"))
                receipt = deliver.gate.read(Path(result["handoff"]))
                self.assertEqual(receipt["purpose"], "xlsx-edit")
                self.assertEqual(receipt["bindings"], {"files": deliver.input_fingerprints([batch, workbook])})
                self.assertEqual(start.call_args.args[-1], deliver.scope_sha256(receipt))
                plan.update(schema=2, images={"schema": 1, "replacements": [{"card_id": "card_a", "picture": 2}]},
                            relay_sha256=["f" * 64])
                batch.write_text(json.dumps(plan), encoding="utf-8")
                swapped, code = deliver.deliver(args)
                self.assertEqual((code, swapped["status"]), (0, "preview_ready"))
                swap_receipt = deliver.gate.read(Path(swapped["handoff"]))
                self.assertEqual(swap_receipt["bindings"], {"files": deliver.input_fingerprints([batch, workbook])})
                self.assertNotEqual(swap_receipt["bindings"], receipt["bindings"])
                batch.write_text(json.dumps({**plan, "schema": 3}), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "同一批次"):
                    deliver.deliver(args)
                batch.write_text(json.dumps(plan), encoding="utf-8")
                workbook.write_bytes(b"different workbook")
                with self.assertRaisesRegex(ValueError, "同一批次"):
                    deliver.deliver(args)
                args.bind_input = [workbook, batch]
                with self.assertRaisesRegex(ValueError, "按顺序"):
                    deliver.deliver(args)
                self.assertEqual(start.call_count, 2)
                self.assertEqual(signal.call_count, 2)
                self.assertEqual(signal.call_args.args[2]["scope"], "prewrite")

    def test_studio_bound_preview_omits_secrets_and_does_not_claim_chat_delivery(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
                "DSH_SESSION_ID": "fixture", "MEMO_CARDEST_REGISTRY": str(Path(tmp) / "tasks")}):
            url = "http://127.0.0.1:34567/"
            health = dict(txt_sha256="a"*64, token="private-server-key", media_sha256="b"*64)
            row = dict(txt_sha256=health["txt_sha256"], token=health["token"],
                       painted_media=health["media_sha256"], prewrite_scope="c"*64)
            health["scope_sha256"] = row["prewrite_scope"]
            digest = deliver.gate.sha(json.dumps(health, sort_keys=True, separators=(",", ":")).encode())
            for scope in ("prewrite", "batch", "task"):
                result = deliver.preview_ready(scope, 2, url, deliver.health_digest(row), "test")
                self.assertEqual(result["chat_delivery"], "pending")
                self.assertIn(url, result["final_message"])
                record, = (Path(tmp) / "activity").glob("*.json")
                payload = json.loads(record.read_bytes())
                self.assertNotIn(health["token"], str(payload) + str(result))
                self.assertEqual(payload["session_id"], "session-fixture")
                self.assertEqual(payload["creator_preview"], dict(scope=scope, url=url, health_sha256=digest, cards=2))
            deliver.signal("检查平台待交接", "AI 核验中")
            self.assertNotIn("creator_preview", json.loads(record.read_bytes()))
