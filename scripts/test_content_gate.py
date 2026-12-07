"""Synthetic excerpts and simulated sends; no account or network."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import api_batch
import api_batch_gate as gate
import change_journal as cj
from content_gate import binding_basis
from test_api_batch_gate import task_for
from upload_task import WriteResult


FULL = "the maintenance of the irrigation system and the protection of crops from coldness."
SHORT = "the maintenance of the"


def fixture(root, *, body=FULL, wrong_attach=False, wrong_chapter=False, omit_unit=False):
    source = root / "source.txt"
    first = "1. Irrigation: " + FULL.replace("the irrigation", "the\nirrigation", 1)
    second = "2. See the beauty of ice and snow while travelling. 'when' introduces the time clause."
    source.write_text(first + "\n" + second, encoding="utf-8")
    plan, frozen, journal = (root / name for name in ("visual-plan.json", "frozen.json", "journal.json"))
    requirements = [
        dict(id="answer", kind="verbatim", card_key="a", side="back", expected=FULL),
        dict(id="chapter", kind="chapter", card_key="a", expected="chapter-a"),
        dict(id="when", kind="meaning", card_key="b", side="back", expected="time-clause explanation"),
    ]
    units = [
        dict(id="u1", locator="source lines 1–2", start_line=1, end_line=2, excerpt=first,
             status="required", requirements=requirements[:2]),
        dict(id="u2", locator="source line 3", start_line=3, end_line=3, excerpt=second,
             status="required", requirements=requirements[2:]),
    ]
    gate.save_new(plan, dict(schema=1, sources={"test": str(source)},
        cards=[dict(card=i, key=key, source_id="test", source_ref=f"fixture {key}",
                    chapter="API 回读取证", front=[q], back=[a])
               for i, (key, q, a) in enumerate((("a", "Irrigation", SHORT),
                                                 ("b", "Time clause", "when")), 1)],
        content_coverage={"test": units[:1] if omit_unit else units}))
    gate.freeze(plan, frozen)
    note = "Explains how when introduces the time clause."
    candidates = [("a", "Irrigation", body + ("\n" + note if wrong_attach else ""),
                   "wrong" if wrong_chapter else "chapter-a"),
                  ("b", "Time clause", "when" + ("" if wrong_attach else "\n" + note), "chapter-b")]
    items = []
    for key, q, answer, chapter in candidates:
        expected = dict(deck_id="synthetic-coverage", chapter_id=chapter, card_id="mock-" + key,
                        grammar_version=3, content=q + "\n---\n" + answer)
        items.append(dict(key=key, operation="update", source_material="non_docx", expected=expected,
                          baseline=dict(expected, revision=7, content=q + "\n---\n" + answer + " legacy extra")))
    state = cj.mutate(journal, "init", plan=dict(task_id="content-audit", account_alias="fixture", items=items))
    receipt = dict(schema=1, reviewer="fixture", **binding_basis(state, gate.file_sha(plan)),
                   source_units={u["id"]: dict(verdict="required", observation=u["locator"]) for u in units},
                   requirements={r["id"]: dict(verdict="pass", card_key=r["card_key"],
                                               observation=r["expected"], observed_text=note)
                                 for r in requirements},
                   cards={i["key"]: dict(verdict="pass", observation="Compared fixture body against source")
                          for i in items})
    return plan, frozen, journal, receipt


class ContentGateTests(TestCase):
    def setUp(self):
        # This suite tests source coverage/revision, not the separate creator
        # platform service (tested against loopback in test_api_batch_gate).
        checker = patch("api_batch_gate.current_prewrite", return_value={"preview_url": "fixture"})
        checker.start()
        self.addCleanup(checker.stop)

    def test_missing_source_tail_never_freezes(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "original_text_tail_missing"):
                fixture(Path(tmp), omit_unit=True)
            self.assertFalse((Path(tmp) / "frozen.json").exists())

    def test_format_ok_but_truncated_misattached_or_wrong_chapter_cannot_stage(self):
        for changes, reason in (({"body": SHORT}, "required_text_missing:answer"),
                                ({"wrong_attach": True}, "required_text_missing:when"),
                                ({"wrong_chapter": True}, "wrong_chapter:chapter")):
            with self.subTest(changes=changes), TemporaryDirectory() as tmp:
                plan, frozen, journal, receipt = fixture(Path(tmp), **changes)
                gate.save_new(gate.content_review_path(journal), receipt)
                with self.assertRaisesRegex(ValueError, reason):
                    gate.stage(journal, plan, frozen)
                self.assertFalse(gate.gate_dir(journal).exists())

    def test_missing_pending_and_stale_reviews_cannot_stage(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan, frozen, journal, receipt = fixture(root)
            path = gate.content_review_path(journal)
            with patch("builtins.print") as output:
                self.assertEqual(api_batch.main(["next", "--batch", str(root)]), 2)
                self.assertIn("content_review", output.call_args.args[0])
                self.assertIn("content-evidence", output.call_args.args[0])
            for invalid, reason in (
                (None, "receipt_required"),
                (dict(receipt, requirements={}), "requirement_review_scope_mismatch"),
                (dict(receipt, cards=dict(receipt["cards"], b={"verdict": "pending"})), "candidate_not_passed"),
                (dict(receipt, candidate_sha256="old"), "receipt_missing_or_stale"),
            ):
                if invalid is not None:
                    cj.save(path, invalid)
                with self.assertRaisesRegex(ValueError, reason):
                    gate.stage(journal, plan, frozen)
            self.assertFalse(gate.gate_dir(journal).exists())

    def test_old_binding_or_changed_evidence_never_calls_send(self):
        for change in ("old_binding", "receipt", "source"):
            with self.subTest(change=change), TemporaryDirectory() as tmp:
                plan, frozen, journal, receipt = fixture(Path(tmp))
                path = gate.content_review_path(journal)
                gate.save_new(path, receipt)
                root = gate.stage(journal, plan, frozen)
                binding_path = root / "binding.json"
                if change == "old_binding":
                    binding = gate.read(binding_path)
                    del binding["content_review"]
                    cj.save(binding_path, binding)
                elif change == "receipt":
                    cj.save(path, dict(receipt, reviewer="changed after stage"))
                else:
                    with (Path(tmp) / "source.txt").open("a", encoding="utf-8") as original:
                        original.write("\nSource changed after stage.")
                gate.save_new(root / "local.json", {"binding_sha256": gate.file_sha(binding_path)})
                send = Mock()
                with task_for(journal) as task:
                    with self.assertRaisesRegex(cj.JournalError, "content_gate_"):
                        task.execute_write("a", send, lambda _: None)
                send.assert_not_called()
                self.assertEqual(cj.read_json(journal)["items"][0]["status"], "planned")

    def test_complete_answer_can_be_shorter_than_old_and_reaches_send(self):
        with TemporaryDirectory() as tmp:
            plan, frozen, journal, receipt = fixture(Path(tmp))
            gate.save_new(gate.content_review_path(journal), receipt)
            root = gate.stage(journal, plan, frozen)
            gate.save_new(root / "local.json", {"binding_sha256": gate.file_sha(root / "binding.json")})
            send = Mock()
            with task_for(journal) as task:
                baseline = task.snapshot()["items"][0]["baseline"]
                fetch = Mock(return_value=baseline)
                result = task.execute_write("a", send, lambda _: WriteResult("confirmed", "mock-a"),
                                            fetch_baseline=fetch)
                fetch.assert_called_once_with("synthetic-coverage", "mock-a")
            self.assertEqual(result.kind, "confirmed")
            send.assert_called_once()

    def test_stale_or_unavailable_update_never_sends(self):
        for reason in ("content", "revision", "chapter_id", "deck_id", "card_id",
                       "grammar_version", "missing_callback", "missing_revision", "timeout"):
            with self.subTest(reason=reason), TemporaryDirectory() as tmp:
                plan, frozen, journal, receipt = fixture(Path(tmp))
                gate.save_new(gate.content_review_path(journal), receipt)
                root = gate.stage(journal, plan, frozen)
                gate.save_new(root / "local.json", {"binding_sha256": gate.file_sha(root / "binding.json")})
                send = Mock()
                with task_for(journal) as task:
                    actual = dict(task.snapshot()["items"][0]["baseline"])
                    fetch = Mock(return_value=actual)
                    if reason == "missing_callback":
                        fetch = None
                    elif reason == "missing_revision":
                        del actual["revision"]
                    elif reason == "timeout":
                        fetch.side_effect = TimeoutError("not available")
                    elif reason in ("revision", "grammar_version"):
                        actual[reason] += 1
                    else:
                        actual[reason] += "-changed-after-first-write"
                    with self.assertRaises(cj.UpdateBaselineBlocked):
                        task.execute_write("a", send, Mock(), fetch_baseline=fetch)
                send.assert_not_called()
                item = cj.read_json(journal)["items"][0]
                self.assertEqual([h["state"] for h in item["history"]], ["planned"])

    def test_retry_checks_again_and_never_replays_the_old_body(self):
        with TemporaryDirectory() as tmp:
            plan, frozen, journal, receipt = fixture(Path(tmp))
            gate.save_new(gate.content_review_path(journal), receipt)
            root = gate.stage(journal, plan, frozen)
            gate.save_new(root / "local.json", {"binding_sha256": gate.file_sha(root / "binding.json")})
            with task_for(journal) as task:
                old = task.snapshot()["items"][0]["baseline"]
                fetch = Mock(side_effect=[old, dict(old, revision=8, content="first correction")])
                send = Mock()
                task.execute_write("a", send, lambda _: WriteResult("rejected"), fetch_baseline=fetch)
                with self.assertRaisesRegex(cj.UpdateBaselineBlocked, "update_baseline_changed"):
                    task.retry_rejected("a", send, Mock(), authorized=True, max_retries=1,
                                        fetch_baseline=fetch)
                self.assertEqual(fetch.call_count, 2)
                send.assert_called_once()
                self.assertEqual(task.snapshot()["items"][0]["status"], "planned")

    def test_second_journal_cannot_undo_first_update_from_cached_snapshot(self):
        with TemporaryDirectory() as tmp, patch("api_batch_gate.authorize"):
            root = Path(tmp)
            old = dict(deck_id="synthetic-1-17", chapter_id="chapter", card_id="1-17",
                       grammar_version=3, content="② a ③ b", revision=7)
            live = dict(old)
            fetch = Mock(side_effect=lambda deck, card: dict(live))
            for index, body in enumerate(("② a\n③ b", "② (1) a (3) b")):
                path = root / f"pass-{index}.json"
                expected = {k: old[k] for k in cj.FIELDS}
                expected["content"] = body
                cj.mutate(path, "init", plan=dict(task_id=f"pass-{index}", account_alias="fixture",
                          items=[dict(key="1-17", operation="update", source_material="non_docx",
                                      expected=expected, baseline=old)]))
                send = Mock(side_effect=lambda: live.update(content=body, revision=live["revision"] + 1))
                with task_for(path) as task:
                    args = ("1-17", send, lambda _: WriteResult("confirmed", "1-17"))
                    if index == 0:
                        task.execute_write(*args, fetch_baseline=fetch)
                        send.assert_called_once()
                    else:
                        with self.assertRaisesRegex(cj.UpdateBaselineBlocked, "content, revision"):
                            task.execute_write(*args, fetch_baseline=fetch)
                        send.assert_not_called()
            self.assertEqual(live["content"], "② a\n③ b")
            self.assertEqual(fetch.call_count, 2)
