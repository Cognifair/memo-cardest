from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import change_journal as cj
from single_instance import AlreadyRunning
from upload_task import UploadTask, WriteResult
import write_guard


class DeckWriteGuardTests(unittest.TestCase):
    def test_worker_exclusion_uses_os_lock_across_processes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = dict(os.environ, USERPROFILE=str(root), HOME=str(root))
            child = subprocess.Popen([sys.executable, "-B", "-c",
                "import write_guard; "
                "guard = write_guard.worker('fixture-deck'); guard.__enter__(); "
                "print('locked', flush=True); input(); guard.__exit__(None,None,None)"],
                cwd=Path(__file__).resolve().parent, env=env,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            try:
                self.assertEqual(child.stdout.readline().strip(), "locked")
                with patch("pathlib.Path.home", return_value=root):
                    self.assertEqual(write_guard.control("request-stop", "fixture-deck")["guarded_worker"],
                                     "holding_lock")
                    with self.assertRaises(AlreadyRunning):
                        with write_guard.worker("fixture-deck"):
                            self.fail("parallel deck worker")
            finally:
                child.communicate("\n", timeout=10)
            with patch("pathlib.Path.home", return_value=root):
                status = write_guard.control("status", "fixture-deck")
                self.assertEqual(status["guarded_worker"], "not_holding_lock")
                self.assertTrue(status["stop_requested"])
                self.assertFalse(status["in_flight_or_legacy_writer_excluded"])

    def test_stop_after_first_request_blocks_next_worker_send(self):
        with tempfile.TemporaryDirectory() as tmp, patch("api_batch_gate.authorize"):
            root = Path(tmp)
            def journal(name):
                path = root / (name + ".json")
                cj.mutate(path, "init", plan=dict(task_id=name, account_alias="fixture", items=[
                    dict(key=k, operation="create", baseline=None, source_material="non_docx",
                         expected=dict(deck_id="fixture", chapter_id="chapter", card_id=None,
                                       content="题\n---\n答", grammar_version=3))
                    for k in ("a", "b")]))
                return path

            def open_task(path):
                return UploadTask.open(path, registry=root / "registry", allow_custom_registry=True)

            with patch("pathlib.Path.home", return_value=root):
                left, right = journal("left"), journal("right")
                send = Mock()
                with open_task(left) as task, open_task(right) as competitor:
                    task.execute_write("a", lambda: None, lambda _: WriteResult("confirmed", "a"))
                    with self.assertRaises(AlreadyRunning):
                        competitor.execute_write("a", send, lambda _: None)
                    write_guard.control("request-stop", "fixture")
                    with self.assertRaises(write_guard.WriteStopped):
                        task.execute_write("b", send, lambda _: None)
                    self.assertEqual(task.snapshot()["items"][1]["status"], "planned")
                send.assert_not_called()

