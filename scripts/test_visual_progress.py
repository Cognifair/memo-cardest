import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from visual_progress import run_with_visual_progress


class VisualStudioProgressTests(unittest.TestCase):
    def test_capture_and_verify_publish_distinct_status(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = root / "plan.json"
            plan.write_text('{"cards":[{},{}]}', encoding="utf-8")
            with patch.dict(os.environ, {"DSH_SESSION_ID": "test", "MEMO_CARDEST_REGISTRY": str(root / "tasks")}):
                for command, status, code, final, count in (
                    ("capture", "awaiting_visual_review", 3, "visual_pending", 0),
                    ("capture", "block", 2, "visual_block", 1),
                    ("verify", "pass", 0, "visual_pass", 2),
                ):
                    before = set((root / "scan").glob("*.json"))

                    def execute(args):
                        record, = set((root / "scan").glob("*.json")) - before
                        live = json.loads(record.read_text(encoding="utf-8"))
                        self.assertEqual((live["unit"], live["done"], live["session_id"]),
                                         ("visual_" + command, 0, "session-test"))
                        args.visual_progress_file.write_text("1", encoding="ascii")
                        return {"status": status}, code

                    self.assertEqual(run_with_visual_progress(SimpleNamespace(command=command, plan=plan), execute),
                                     ({"status": status}, code))
                    record, = set((root / "scan").glob("*.json")) - before
                    end = json.loads(record.read_text(encoding="utf-8"))
                    self.assertEqual((end["phase"], end["unit"], end["done"]), ("closed", final, count))

    def test_scoped_reviews_do_not_claim_delivery(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, DSH_SESSION_ID="scope",
                                                      MEMO_CARDEST_REGISTRY=str(Path(tmp) / "tasks")):
            plan = Path(tmp) / "plan.json"
            plan.write_text('{"cards":[{},{}]}', encoding="utf-8")
            args = SimpleNamespace(command="verify", plan=plan, journal=[], review_phase="readback_exceptions",
                                   visual_plan_override=({"cards": [{}]}, "digest"))
            run_with_visual_progress(args, lambda _: ({"status": "pass"}, 0))
            path, = (Path(tmp) / "scan").glob("*.json")
            event = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual((event["unit"], event["total"]), ("visual_verify", 1))

    def test_no_session_has_no_registry(self):
        with patch.dict(os.environ, {"DSH_SESSION_ID": ""}):
            args = SimpleNamespace(command="capture")
            self.assertEqual(run_with_visual_progress(args, lambda _: ({}, 3)), ({}, 3))
            self.assertFalse(hasattr(args, "visual_progress_file"))
