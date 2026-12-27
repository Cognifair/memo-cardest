"""Exercise real startup and navigation with synthetic shared state. Never use a live account."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import mc4
import check_updates as sync


class StartupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.batch = self.root / "batch"
        self.batch.mkdir()
        self.state = self.root / "state"
        self.path = self.state / "memo-cardest.json"
        self.argv = ["next", "--batch", str(self.batch)]
        for obj, name, value in [(sync, "DEFAULT_STATE", self.state),
                                 (sync, "fetch_manifest", self.no_remote),
                                 (sync, "apply_update", self.no_remote)]:
            patcher = patch.object(obj, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def no_remote(self, *args):
        self.fail("Unexpected network or update")

    def call(self, argv):
        with redirect_stdout(io.StringIO()) as out:
            code = mc4.main(argv)
        return code, json.loads(out.getvalue())

    def test_startup_gates_consent_then_reuses_for_another_batch(self):
        argv = self.argv + ["--startup", "--task-dir", str(self.root)]
        code, row = self.call(argv)
        self.assertEqual((code, row["stage"], row["s0"]["status"]), (0, "sync", "needs_consent"))
        self.assertFalse(row["delivery_ready"])
        with redirect_stdout(io.StringIO()):
            sync.main(["sync-consent", "off"])
        code, row = self.call(argv)
        self.assertEqual((code, row["stage"], row["s0"]["status"]), (0, "route", "off"))
        self.assertEqual(row["next"]["question"]["id"], "membership")
        self.assertFalse(row["read_only"])
        second = self.root / "another"
        second.mkdir()
        route = second / "delivery-route.json"
        raw = json.dumps({"delivery": "txt-file", "delivery_evidence": "我自己导", "sync": "pending"}).encode()
        route.write_bytes(raw)
        code, row = self.call(["next", "--batch", str(second), "--startup", "--task-dir", str(self.root)])
        self.assertTrue(row["s0"]["task_reused"])
        self.assertEqual(row["stage"], "member")
        self.assertEqual(route.read_bytes(), raw)
        self.assertEqual(row["write_authorization"], "not_checked")

    def test_read_only_and_offline_never_start_sync(self):
        for cmd in (self.argv, self.argv + ["--offline"], ["status", *self.argv[1:]]):
            self.assertTrue(self.call(cmd)[1]["read_only"])
        for cmd in (self.argv + ["--startup", "--offline"], self.argv + ["--refresh"],
                    ["status", *self.argv[1:], "--startup"]):
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                self.call(cmd)
        self.assertFalse(self.state.exists())

    def test_update_of_loaded_skill_stops_even_if_save_fails(self):
        report = {"status": "error", "sync_report": {"updated": [{"id": "memo-cardest"}]}}
        with patch.object(sync, "startup", return_value=report):
            code, row = self.call(self.argv + ["--startup"])
        self.assertEqual((code, row["stage"]), (2, "restart"))
        self.assertFalse(row["delivery_ready"])

    def test_damaged_state_is_not_consent_or_a_new_question(self):
        self.state.mkdir()
        self.path.write_bytes(b"{broken")
        code, row = self.call(self.argv + ["--startup"])
        self.assertEqual((code, row["stage"], row["s0"]["reason"]), (0, "route", "state_read_failed"))
        self.assertIn("sync_notice", row)
        self.assertEqual(self.path.read_bytes(), b"{broken")
