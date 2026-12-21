from argparse import Namespace
from pathlib import Path
from subprocess import Popen
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.request import urlopen

import deliver
import task_delivery as task
from api_batch_gate import gate_dir, save_new


class TaskDeliveryTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = self.root = Path(temp.name)
        source = root / "plan.json"
        self.scope = root / "scope.json"
        save_new(source, dict(schema=1, deck_id="deck", keys=["a", "b"]))
        task.run(Namespace(route="freeze-task", plan=source, out=self.scope))

    def batch(self, label, key, *, deck="deck", card_id=None):
        journal = self.root / label / "journal.json"
        folder = gate_dir(journal)
        folder.mkdir(parents=True)
        body = folder / "verified.txt"
        body.write_bytes(b"verified")
        snapshots = folder / "snapshots.json"
        save_new(snapshots, dict(cards={key: dict(deck_id=deck, card_id=card_id or key)}))
        save_new(folder / "delivery.json", dict(journals=[str(journal)], snapshots=str(snapshots),
                    reviewed_cards=1, evidence_txt=str(body), txt_sha256=task.gate.file_sha(body)))
        return journal

    def run_task(self, *journals):
        return task.run(Namespace(route="task", scope=self.scope, journal=list(journals)))

    def test_missing_batch_is_not_task_complete(self):
        batch = self.batch("A", "a")
        with patch("task_delivery.gate.delivery_current", return_value=True), \
                patch("deliver.current", return_value=dict(preview_url="http://127.0.0.1:12345/",
                    token="test", txt_sha256="a", painted_media="b")), \
                patch("deliver.signal") as signal, patch("deliver.launch") as launch:
            result, code = self.run_task(batch)
            self.assertEqual((code, result["status"], result["missing_keys"]), (3, "task_pending", ["b"]))
            self.assertEqual(signal.call_args.args[0], "任务待交接")
            launch.assert_not_called()

    def test_mixed_deck_and_duplicate_cards_are_rejected(self):
        a = self.batch("A", "a")
        wrong = self.batch("Wrong", "b", deck="other")
        duplicate = self.batch("Dup", "b", card_id="a")
        with patch("task_delivery.gate.delivery_current", return_value=True), \
                patch("deliver.current", return_value=None), patch("deliver.signal") as signal:
            with self.assertRaisesRegex(ValueError, "目标牌组"):
                self.run_task(a, wrong)
            with self.assertRaisesRegex(ValueError, "真实卡片"):
                self.run_task(a, duplicate)
            signal.assert_not_called()

    def test_multi_batch_real_index_and_completion(self):
        a, b = self.batch("A", "a"), self.batch("B", "b")
        real_current = deliver.current
        url_a, url_b = "http://127.0.0.1:12345/", "http://127.0.0.1:12346/"

        def current(path, *args):
            if path.name == "handoff.json":
                return dict(preview_url=url_a if path.parent == gate_dir(a) else url_b,
                            token="test", txt_sha256="a", painted_media="b")
            return real_current(path, *args)

        def start(*args, **kwargs):
            process = Popen(*args, **kwargs)
            def stop():
                if process.poll() is None:
                    process.terminate()
                process.wait(timeout=5)
            self.addCleanup(stop)
            return process

        with patch("task_delivery.gate.delivery_current", return_value=True), \
                patch("deliver.current", side_effect=current), patch("deliver.signal") as signal, \
                patch("deliver.subprocess.Popen", side_effect=start):
            result, code = self.run_task(b, a)
            self.assertEqual((code, result["scope"], result["reviewed_cards"]), (0, "task", 2))
            self.assertEqual((result["status"], result["chat_delivery"]), ("preview_ready", "pending"))
            self.assertEqual(signal.call_args.args[2]["url"], result["preview_url"])
            self.assertIn(result["preview_url"], result["final_message"])
            with urlopen(result["preview_url"], timeout=3) as response:
                html = response.read().decode()
            self.assertLess(html.index(url_a), html.index(url_b))
            self.assertEqual(self.run_task(a, b)[0]["preview_url"], result["preview_url"])
