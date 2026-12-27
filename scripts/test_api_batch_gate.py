"""No credentials/network: simulated writers and mock client witnesses, real production gates."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import Mock, patch

import api_batch_gate as gate
import change_journal as cj
import check_api_visual as g4
from deliver import scope_sha256
from test_check_visual_media import swatch
from test_media_safety import make_docx
from upload_task import UploadTask, WriteResult


def setup(root, word=False, *, legacy=False):
    source = root / ("source.docx" if word else "source.txt")
    if word:
        make_docx(source)
    else:
        source.write_text("独立源：题一；题二。", encoding="utf-8")
    plan = root / "visual-plan.json"
    gate.save_new(plan, {"schema": 1, "sources": {"origin": str(source)}, "cards": [
        dict(card=i, chapter=g4.CHAPTER, source_ref=f"source #{i}", source_id="origin",
             key=f"q{i}", front=[f"题{i}"], back=["答案"])
        for i in (1, 2)]})
    frozen = root / "frozen.json"
    gate.freeze(plan, frozen)
    if legacy:
        # Re-create the pre-v2 on-disk freeze for continuation tests only.
        old = gate.read(frozen)
        del old["review_policy_sha256"]
        cj.save(frozen, old)
    journal = root / "journal.json"
    cj.mutate(journal, "init", plan=dict(task_id="pilot-gate", account_alias="synthetic",
        items=[dict(key=f"q{i}", operation="create", baseline=None, source_material="non_docx",
                    expected=dict(deck_id="demo-deck", chapter_id="demo-chapter", card_id=None,
                                  grammar_version=3, content=f"题{i}\n---\n答案"))
               for i in (1, 2)]))
    return plan, frozen, journal


def task_for(journal):
    return UploadTask.open(journal, registry=journal.parent / "registry", allow_custom_registry=True)


def write_fixture(task, key):
    body = next(i["expected"] for i in task.snapshot()["items"] if i["key"] == key)
    confirmed = WriteResult("confirmed", "mock-" + key)
    task.execute_write(key, lambda: 201, lambda _: confirmed)
    task.verify(key, lambda: dict(body, card_id=confirmed.card_id))


@contextmanager
def prewrite_fixture(journal):
    """Synthetic loopback fixture: test the production check, not the renderer."""
    txt, _, bind, count = gate.prewrite_inputs(journal)
    path = gate.gate_dir(journal) / "api-prewrite-handoff.json"
    row = dict(schema=2, purpose="api-prewrite", txt_sha256=gate.file_sha(txt), proof_sha256="a" * 64,
               bindings={"binding_sha256": bind}, reviewed_cards=count, token="1" * 32, painted_media="b" * 64)
    health = dict(txt_sha256=row["txt_sha256"], token=row["token"],
                  media_sha256=row["painted_media"], scope_sha256=scope_sha256(row))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200 if self.path == "/handoff-health" else 404)
            self.end_headers()
            self.wfile.write(json.dumps(health).encode("ascii"))

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        row["preview_url"] = f"http://127.0.0.1:{server.server_port}/"
        cj.save(path, row)
        thread = Thread(target=lambda: server.serve_forever(poll_interval=.02), daemon=True)
        thread.start()
        try:
            yield path
        finally:
            server.shutdown()
            thread.join()


def mock_client_receipt(root, verdict="pass"):
    """Synthetic evidence for testing receipt policy only; not a Markji screenshot."""
    rows = []
    for i in (1, 2):
        img = root / f"synthetic-{i}.png"
        img.write_bytes(swatch(50 + i))
        rows.append(dict(png=img.name, png_sha256=gate.file_sha(img), observation="测试桩：非真实端",
                         verdict=verdict, checked_at=cj.now()))
    return dict(schema=1, surface="markji_web_signed_in", reviewer="synthetic fixture",
                deck_list=dict(rows[0], deck_id="demo-deck"),
                cards=[dict(rows[1], key="q1", card_id="mock-q1", chapter_id="demo-chapter")])


class ApiBatchGateTests(unittest.TestCase):
    def test_stage_requires_separate_image_and_table_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan_path, _, journal = setup(root)
            plan = gate.read(plan_path)
            plan["cards"][0].update(source_has_figures=True, source_has_tables=True)
            def stage(attempt):
                plan_path.write_text(json.dumps(plan), encoding="utf-8")
                frozen = root / f"frozen-{attempt}.json"
                gate.freeze(plan_path, frozen)
                return gate.stage(journal, plan_path, frozen)
            with self.assertRaisesRegex(ValueError, "image_mode_requires_user_confirmation"):
                stage(1)
            plan["media_decisions"] = {"origin": {"image_mode": "original", "image_user_evidence": "fixture reply #1"}}
            with self.assertRaisesRegex(ValueError, "table_style_requires_user_confirmation"):
                stage(2)
            plan["media_decisions"]["origin"].update(table_style="white", table_user_evidence="fixture reply #2")
            self.assertTrue((stage(3) / "binding.json").is_file())

    def test_repeated_media_is_a_review_signal_not_a_delete_rule(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sources = {}
            for i in range(6):
                docx = root / f"source-{i}.docx"
                make_docx(docx, image_width=80)
                # Distinct documents with identical embedded media. The sixth is a byte-identical copy.
                with docx.open("ab") as stream:
                    stream.write(bytes([min(i, 4)]))
                sources[str(i)] = dict(kind="word", sha256=gate.file_sha(docx), path=str(docx))
            audit = gate.media_inventory(sources)
            self.assertEqual(sorted(audit["cross_volume"].values()), [5, 5])
            self.assertTrue(audit["small_by_source"])
            cards, items = [], []
            for i in range(6):
                media_id = f"different-id.{i}"
                manifest = root / f"converted-{i}.json"
                gate.save_new(manifest, {"files": {media_id: {"converted_sha256": "a" * 64}}})
                cards.append({"source_id": str(i)})
                items.append({"expected": {"content": f"[Pic#ID/{media_id}#]"},
                              "source_material": {"docx_manifest": str(manifest)}})
            after_conversion = gate.converted_media_inventory(sources, cards, items)
            self.assertEqual(after_conversion, {"converted_sha256": {"a" * 64: 5}, "media_id": {}})

    def test_untouched_executor_cannot_send_or_claim_g4(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, _, journal = setup(Path(tmp))
            send = Mock()
            with task_for(journal) as task:
                with self.assertRaisesRegex(cj.JournalError, "g4_write_binding_required"):
                    task.execute_write("q1", send, lambda _: None)
            send.assert_not_called()
            self.assertEqual(cj.read_json(journal)["items"][0]["status"], "planned")

    def test_word_cannot_be_declared_non_docx_and_frozen_source_cannot_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan, frozen, journal = setup(root, word=True)
            with self.assertRaisesRegex(ValueError, "word_origin_requires"):
                gate.stage(journal, plan, frozen)
            with (root / "source.docx").open("ab") as f:
                f.write(b"changed")
            with self.assertRaisesRegex(ValueError, "original_source_changed"):
                gate.stage(journal, plan, frozen)

    def test_postwrite_preview_needs_exact_and_current_get(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan, frozen, journal = setup(root, legacy=True)
            home = gate.stage(journal, plan, frozen)
            binding = gate.read(home / "binding.json")
            gate.save_new(home / "local.json", {"binding_sha256": gate.file_sha(home / "binding.json")})
            snapshots = gate.snapshots_path(journal)
            gate.save_new(snapshots, {"schema": 1, "cards": {}})
            with self.assertRaisesRegex(ValueError, "pilot_needs_exact_staged_independent_get"):
                gate.expansion_basis(journal, gate.read(journal), binding)
            with prewrite_fixture(journal), task_for(journal) as task:
                write_fixture(task, "q1")
                original = gate.read(snapshots)
                before = gate.expansion_basis(journal, gate.read(journal), binding)
                task.verify("q1", lambda: original["cards"]["q1"])
            self.assertEqual(before, gate.expansion_basis(journal, gate.read(journal), binding))
            original["cards"]["q1"]["content"] += " changed"
            cj.save(snapshots, original)
            with self.assertRaisesRegex(ValueError, "快照与本次回读记录不一致"):
                gate.expansion_basis(journal, gate.read(journal), binding)

    def test_pilot_local_real_client_and_default_get_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan, frozen, journal = setup(root, legacy=True)
            home = gate.stage(journal, plan, frozen)
            self.assertEqual(gate.read(home / "binding.json")["pilot_keys"], ["q1"])
            send = Mock()
            with task_for(journal) as task:
                with self.assertRaisesRegex(cj.JournalError, "g4_local_pilot_review_required"):
                    task.execute_write("q1", send, lambda _: None)
            proof = root / "synthetic-client.json"
            gate.save_new(proof, mock_client_receipt(root, "block"))
            with (
                patch("check_txt_visual.evidence_queue", return_value=([], "a" * 64, None, "b" * 64)),
                patch("check_txt_visual.verify_review") as review,
            ):
                gate.approve_local(journal, home / "report.json", proof)
                review.assert_called_once()
            self.enterContext(prewrite_fixture(journal))
            with task_for(journal) as task:
                write_fixture(task, "q1")
                self.assertEqual(set(gate.read(gate.snapshots_path(journal))["cards"]), {"q1"})
                with self.assertRaisesRegex(cj.JournalError, "g4_postwrite_pilot_required"):
                    task.execute_write("q2", send, lambda _: None)
            send.assert_not_called()
            with self.assertRaisesRegex(ValueError, "client_deck_list_not_passed"):
                gate.approve_client(journal, proof)
            proof = root / "synthetic-ok.json"
            gate.save_new(proof, mock_client_receipt(root))
            gate.approve_client(journal, proof)
            with task_for(journal) as task:
                write_fixture(task, "q2")
                status = task.finish()
                self.assertTrue(status["all_verified"])
                self.assertEqual(status["visual_delivery"], "not_passed")
                self.assertEqual(task.record["lifecycle"], "partial")
            self.assertEqual(set(gate.read(gate.snapshots_path(journal))["cards"]), {"q1", "q2"})
            # Explicitly test that content swapped after trial is not authorized.
            state = cj.read_json(journal)
            state["items"][1]["expected"]["content"] += "差异"
            with self.assertRaisesRegex(ValueError, "g4_bound_scope_changed"):
                gate.authorize(journal, state, "q2")

    def test_no_send_without_live_full_batch_handoff_for_the_exact_projection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan, frozen, journal = setup(root, legacy=True)
            home = gate.stage(journal, plan, frozen)
            gate.save_new(home / "local.json", {"binding_sha256": gate.file_sha(home / "binding.json")})
            send = Mock()
            txt = home / "prewrite.txt"
            original = txt.read_bytes()
            self.assertIn("题2".encode("utf-8"), original)  # Q2 is not a pilot.
            self.assertIn(b"demo-chapter", original)
            def reject(reason):
                with task_for(journal) as task:
                    with self.assertRaisesRegex(cj.JournalError, reason):
                        task.execute_write("q1", send, lambda _: WriteResult("confirmed", "mock-q1"))
                send.assert_not_called()
                self.assertEqual(gate.read(journal)["items"][0]["status"], "planned")

            reject("g4_prewrite_creator_handoff_required")
            with prewrite_fixture(journal) as receipt:
                txt.write_bytes(original + b"\n")
                reject("g4_prewrite_inputs_missing_or_changed")
                txt.write_bytes(original)
                row = gate.read(receipt)
                cj.save(receipt, dict(row, proof_sha256="c" * 64))
                reject("g4_prewrite_creator_handoff_required")
                cj.save(receipt, row)
            reject("g4_prewrite_creator_handoff_required")
            with prewrite_fixture(journal), task_for(journal) as task:
                task.execute_write("q1", send, lambda _: WriteResult("confirmed", "mock-q1"))
                send.assert_called_once_with()

    @unittest.skipUnless(os.environ.get("MEMO_API_PILOT_E2E"), "requires official offline renderer cache and Chrome")
    def test_real_local_screenshots_and_preview_expansion_with_simulated_api(self):
        root = Path(os.environ["MEMO_API_PILOT_E2E"]).resolve()
        root.mkdir(parents=True, exist_ok=False)
        plan, frozen, journal = setup(root, legacy=True)
        home = gate.stage(journal, plan, frozen)

        def run(script, *parts, code):
            p = subprocess.run([sys.executable, "-B", str(Path(__file__).with_name(script)), *map(str, parts)],
                               capture_output=True, encoding="utf-8", timeout=120)
            self.assertEqual(p.returncode, code, p.stdout + p.stderr)
            return json.loads(p.stdout)

        def receipt(result):
            rows = [dict(card=x["card"], front="测试桩：核对题面", back="测试桩：核对答案",
                         seen_png_sha256=x["png_sha256"], verdict="pass") for x in result["queue"]]
            return dict(schema=1, cards=rows, self_errors_found=False, feedback=[], **{
                key: result[key] for key in ("txt_sha256", "plan_sha256", "report_sha256", "web_paste_sha256",
                                              "api_journal_sha256", "api_snapshots_sha256",
                                              "api_original_plan_sha256", "api_binding_sha256",
                                              "api_pilot_get_sha256") if key in result})

        def next_step(stage, code=0):
            result = run("api_batch.py", "next", "--batch", root, "--offline", code=code)
            self.assertEqual(result["stage"], stage, result)
            return result

        next_step("pilot_capture")
        local = run("check_txt_visual.py", "capture", home / "pilot.txt", "--plan", home / "pilot-plan.json",
                    "--output", root / "pilot-shots", "--member", "pro", "--offline", "--width", 375, code=3)
        self.assertEqual(local["status"], "awaiting_visual_review")
        next_step("pilot_review")
        pilot_review = root / "pilot-review.json"
        gate.save_new(pilot_review, receipt(local))
        next_step("record_local")
        gate.approve_local(journal, local["report"], pilot_review, 375)
        next_step("prewrite_capture")
        prewrite = run("check_txt_visual.py", "capture", home / "prewrite.txt", "--plan", home / "prewrite-plan.json",
                       "--output", root / "prewrite-shots", "--member", "pro", "--offline", "--width", 375, code=3)
        self.assertEqual(len(next_step("prewrite_review")["review_queue"]), 2)
        gate.save_new(root / "prewrite-review.json", receipt(prewrite))
        handoff_step = next_step("prewrite_handoff")["next"]
        self.assertIn("已明确委托普通新增不另问批准", handoff_step["action"])
        cmd = handoff_step["argv"]
        before_write = run("deliver.py", *cmd[3:], code=0)
        self.assertEqual(before_write["status"], "preview_ready")
        self.assertEqual(before_write["write_authorization"], "not_checked")
        self.assertIn("不再问写入批准；仅准备或预览则停", before_write["next_action"])
        pilot = next_step("pilot_write")
        self.assertEqual(pilot["prewrite_preview_url"], before_write["preview_url"])
        self.assertEqual(pilot["missing"], ["check_task_write_scope"])
        self.assertEqual(pilot["write_authorization"], "not_checked")
        with task_for(journal) as task:
            write_fixture(task, "q1")
        common = ("--plan", plan, "--journal", journal, "--snapshots", gate.snapshots_path(journal), "--width", 375)
        partial = run("check_api_visual.py", "capture", *common, "--verified-subset", "--offline",
                      "--output", root / "partial", code=3)
        self.assertEqual((partial["scoped_cards"], partial["total_batch_cards"]), (1, 2))
        partial_review = root / "synthetic-partial-receipt.json"
        gate.save_new(partial_review, receipt(partial))
        partial_result = run("check_api_visual.py", "verify", *common, "--verified-subset",
                             "--review", partial_review, "--txt", partial["evidence_txt"],
                             "--report", partial["report"], code=3)
        self.assertEqual(partial_result["status"], "subset_reviewed")
        self.assertFalse((home / "delivery.json").exists())
        next_step("preview_capture")
        rejected = run("api_batch_gate.py", "approve-preview", "--journal", journal, "--plan", plan,
                       "--txt", partial["evidence_txt"], "--report", partial["report"],
                       "--review", partial_review, code=2)
        self.assertEqual(rejected["status"], "block")
        preview = run("check_api_visual.py", "capture", *common, "--expansion-pilot", "--offline",
                      "--output", root / "preview-pilot-shots", code=3)
        self.assertEqual(preview["status"], "awaiting_visual_review")
        self.assertEqual(next_step("preview_review")["review_queue"][0]["key"], "q1")
        preview_review = root / "preview-pilot-review.json"
        gate.save_new(preview_review, receipt(preview))
        cmd = next_step("record_preview")["next"]["argv"]
        screenshot, = Path(preview["report"]).parent.glob("*.png")
        png_bytes = screenshot.read_bytes()
        screenshot.write_bytes(swatch(60))
        self.assertEqual(run("api_batch_gate.py", *cmd[3:], code=2)["status"], "block")
        self.assertFalse((home / "preview.json").exists())
        screenshot.write_bytes(png_bytes)
        recorded = run("api_batch_gate.py", *cmd[3:], code=0)
        self.assertEqual(recorded["client_preview"], "not_checked")
        self.assertFalse((home / "client.json").exists())
        self.assertFalse((home / "delivery.json").exists())
        self.assertEqual(next_step("expand")["eligible_planned_keys"], ["q2"])
        self.assertEqual(run("api_batch.py", "next", "--batch", root, "--pilot-review-mode",
                             "client", code=0)["stage"], "client_review")
        review_bytes = preview_review.read_bytes()
        preview_review.write_bytes(review_bytes + b"\n")
        send = Mock()
        with task_for(journal) as task:
            with self.assertRaisesRegex(cj.JournalError, "g4_expansion_preview_receipt_stale_or_invalid"):
                task.execute_write("q2", send, lambda _: None)
        send.assert_not_called()
        preview_review.write_bytes(review_bytes)
        with task_for(journal) as task:
            write_fixture(task, "q2")
            status = task.finish()
            self.assertTrue(status["all_verified"])
            self.assertEqual(status["visual_delivery"], "not_passed")
            pilot_snapshot = gate.read(gate.snapshots_path(journal))["cards"]["q1"]
            task.verify("q1", lambda: pilot_snapshot)
        next_step("full_capture")
        capture = run("check_api_visual.py", "capture", *common,
                      "--output", root / "full-shots", "--offline", code=3)
        self.assertEqual(capture["status"], "awaiting_visual_review")
        next_step("full_review")
        review = root / "full-review.json"
        gate.save_new(review, receipt(capture))
        next_step("verify_delivery")
        result = run("check_api_visual.py", "verify", *common, "--review", review,
                     "--txt", capture["evidence_txt"], "--report", capture["report"], code=0)
        self.assertTrue(result["guarded_delivery"])
        self.assertEqual(result["client_preview"], "not_checked")
        self.assertEqual(result["expansion_review"], "preview")
        self.assertEqual(next_step("handoff")["status"], "pending")
        with task_for(journal) as task:
            self.assertEqual(task.finish()["visual_delivery"], "pass")
            self.assertEqual(task.record["lifecycle"], "partial")
        handoff = run("deliver.py", "api", "--journal", journal, code=0)
        self.assertEqual((handoff["status"], handoff["scope"]), ("preview_ready", "batch"))
        batch_state = next_step("preview_ready")
        self.assertEqual((batch_state["status"], batch_state["preview_url"]),
                         ("pending", handoff["preview_url"]))
        self.assertEqual(run("deliver.py", "api", "--journal", journal, code=0)["preview_url"],
                         handoff["preview_url"])
        with task_for(journal) as task:
            self.assertEqual(task.finish()["creator_handoff"], "ready")
            self.assertEqual(task.record["lifecycle"], "completed")
        task_plan, task_scope = root / "task-plan.json", root / "task-scope.json"
        snapshot_cards = gate.read(gate.snapshots_path(journal))["cards"]
        gate.save_new(task_plan, dict(schema=1, deck_id=snapshot_cards["q1"]["deck_id"],
                                     keys=list(snapshot_cards)))
        run("deliver.py", "freeze-task", "--plan", task_plan, "--out", task_scope, code=0)
        whole = run("deliver.py", "task", "--scope", task_scope, "--journal", journal, code=0)
        self.assertEqual((whole["scope"], whole["reviewed_cards"], whole["preview_url"]),
                         ("task", 2, handoff["preview_url"]))
        with task_for(journal) as task:
            snapshot = gate.read(gate.snapshots_path(journal))["cards"]["q2"]
            task.verify("q2", lambda: snapshot)
        stale = next_step("full_delivery", code=2)
        self.assertEqual(stale["reason"], "api_visual_capture_not_bound_to_current_get")
