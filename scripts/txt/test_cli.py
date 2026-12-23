import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parent / "cli.py"
SPEC = importlib.util.spec_from_file_location("memo_txt_cli", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class CliTests(unittest.TestCase):
    def test_web_media_passes_opt_in_arguments_to_separate_script(self):
        with patch.object(MODULE, "run", return_value=0) as run:
            self.assertEqual(MODULE.main(["web-media", "--profile", "p", "run", "--commit"]), 0)
        run.assert_called_once_with("web_media.py", ["--profile", "p", "run", "--commit"])

    def test_lint_dispatches(self):
        with patch.object(MODULE, "run", return_value=0) as run:
            self.assertEqual(MODULE.main(["lint", "x.txt", "--require-answer-line"]), 0)
        self.assertEqual(run.call_args.args[0], "lint_txt.py")
        self.assertEqual(run.call_args.args[1], ["x.txt", "--require-answer-line"])

    def test_finalize_passes_member(self):
        with patch.object(MODULE, "run", return_value=1) as run:
            self.assertEqual(MODULE.main(["finalize", "x.txt", "--member", "pro"]), 1)
        self.assertEqual(run.call_args.args[1], ["x.txt", "--member", "pro"])


    def test_finalize_rejects_split_container_header_then_accepts_adjacent(self):
        body = "\n\n### 热学\n正面\n---\n答案\n===\n"
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "cards.txt"
            command = [sys.executable, "-B", str(SCRIPT), "finalize", str(source),
                       "--member", "pro", "--require-answer-line"]
            bad = "牌组名称：测试\r\n \r\n牌组简介：" + body
            source.write_bytes(bad.encode("utf-8"))
            rejected = subprocess.run(command, cwd=tmp, capture_output=True, encoding="utf-8")
            self.assertEqual(rejected.returncode, 1, rejected.stdout)
            self.assertIn('"code": "metadata_not_adjacent"', rejected.stderr)
            self.assertIn('"line": 3', rejected.stderr)
            self.assertEqual(source.read_bytes(), bad.encode("utf-8"))
            source.write_bytes(("牌组名称：测试\n牌组简介：" + body).encode("utf-8"))
            accepted = subprocess.run(command, cwd=tmp, capture_output=True, encoding="utf-8")
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
            import json
            summary = json.loads(accepted.stdout)
            self.assertEqual(summary["status"], "structure_passed")
            self.assertFalse(summary["delivery_ready"])
            self.assertEqual(summary["next"], "visual_review")
            self.assertNotIn("教程", accepted.stdout)
            self.assertFalse((Path(tmp) / "memo-txt-import.gif").exists())
            self.assertNotIn("粘贴 TXT，", accepted.stdout)


if __name__ == "__main__":
    unittest.main()
