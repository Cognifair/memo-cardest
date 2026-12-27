"""Offline entry tests: real batch files, no submission, credentials, or browser."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import api_batch_gate as gate
from test_api_batch_gate import setup
import check_sync


HERE = Path(__file__).resolve().parent


class RouteTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.route = dict(sync="off", delivery="txt-file", delivery_evidence="我自己导", member="free", char_limit=1800,
                          style="designer", source_review="plain", design_ref="sample",
                          docs=dict(tutuji="2026-12-01"), txt_transport="plain")
        self.plan = dict(schema=1, cards=[dict(card=1, chapter="第一章", source_ref="1",
                                              front=["题"], back=["答"])])

    def save(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(data).encode()
        path.write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    def run_next(self, *args, code=0, save=True):
        if save:
            self.save("delivery-route.json", self.route)

        def snapshot():
            return {p: p.read_bytes() if p.is_file() else None for p in self.root.rglob("*")}

        before = snapshot()
        p = subprocess.run([sys.executable, "-B", str(HERE / "mc4.py"), "next", "--batch", str(self.root),
                            *map(str, args)], capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        self.assertEqual(before, snapshot())
        row = json.loads(p.stdout)
        self.assertTrue(row["read_only"])
        self.assertEqual(row["write_authorization"], "not_checked")
        self.assertFalse(row["delivery_ready"])
        self.assertTrue(row["next"]["action"])
        self.assertNotIn("--commit", row["next"].get("argv", []))
        return row

    def plan_txt(self):
        self.save("chapter_plan.json", dict(task_id="mock", source_material="paper", split_mode="explicit",
                                            evidence="one chapter", chapters=["第一章"]))
        self.route["plan_sha256"] = self.save("visual-plan.json", self.plan)

    def test_interrupted_upload_and_proof_drift(self):
        from txt.submission import Submission, file_hash
        self.route.update(delivery="txt-script", target_name="目标")
        self.save("delivery-route.json", self.route)
        source = self.root / "final.txt"
        source.write_bytes(b"example")
        def begin():
            return Submission(source, file_hash(source), "目标", 1)
        first, second = begin(), begin()
        first.mark("create_attempted")
        with self.assertRaises(ValueError):
            second.mark("attempted")
        self.assertEqual(self.run_next(code=2)["stage"], "readback_only")
        first.mark("created")
        first.mark("attempted")
        first.mark("submitted")
        self.save("comparison.json", dict(route="txt", verified=True, count=1, matched=1))
        first.finish(self.root / "comparison.json", True)
        self.assertEqual(self.run_next()["stage"], "readback_verified")
        source.write_bytes(b"modified")
        self.assertEqual(self.run_next(code=2)["stage"], "readback_only")

    def test_word_examples(self):
        import check_txt_visual as visual
        info = dict(count=2, items=[dict(card=1, english="First.", chinese="第一。"),
                                    dict(card=1, english="Second.")])
        self.route.update(kind="word", word_examples=info)
        self.plan.update(kind="word", word_examples=info)
        for delivery in ("openapi", "txt-script"):
            self.route["delivery"] = delivery
            self.assertEqual(self.run_next()["stage"], "example_choice")
        def check(body):
            examples = visual.verify_examples(self.plan, self.route)
            visual.expected_body(["题", "---", "答" + body], self.plan["cards"][0],
                                 dict(sourceLine=1, sourceLastLine=3), examples)
        info.update(choice="auto", evidence="整项委托")
        with self.assertRaises(visual.GateError):
            check("First.第一。")
        check("First.第一。[T#B#Second].")
        info.update(choice="omit")
        check("First.第一。")
        with self.assertRaises(visual.GateError):
            check("")
        info.update(choice="translate")
        with self.assertRaises(visual.GateError):
            check("First.第一。Second.")
        info["items"][1]["translation"] = "第二。"
        check("First.第一。Second.第二。")

    def test_route_setup_resumes_after_membership_without_reasking_it(self):
        self.route = dict(sync="off")
        first = self.run_next()
        self.assertEqual(first["stage"], "route")
        self.assertIn("先确认会员", first["next"]["action"])
        question = first["next"]["question"]
        self.assertEqual(question["question"], "您的墨墨记忆卡账号是专业版吗？")
        self.assertEqual([item["label"] for item in question["options"]], ["是", "否"])
        pro = ["墨墨官方途径（推荐）", "进入网站自动交付（卡片大于1000时推荐）",
               "进入网站手动交付（卡片大于1000时推荐）"]
        free = ["进入网站自动交付", "进入网站手动交付"]
        for member, limit, labels in (("pro", 4500, pro), ("free", 1800, free)):
            with self.subTest(member=member):
                self.route = dict(sync="off", member=member, char_limit=limit)
                row = self.run_next()
                self.assertEqual(row["stage"], "route")
                question = row["next"]["question"]
                self.assertEqual((question["id"], question["header"], question["question"]),
                                 ("delivery", "导入方式", "您想用哪种导入卡片的方式？"))
                self.assertEqual([item["label"] for item in question["options"]], labels)
                self.assertTrue(all(item["description"] for item in question["options"]))
                self.assertIn("不重问会员", row["next"]["action"])
                self.assertIn("不先问样式、牌组或分章", row["next"]["action"])
                self.assertNotIn("只交文件记", row["next"]["action"])
        self.route["sync"] = "needs_consent"
        self.assertEqual(self.run_next()["stage"], "sync")

    def test_file_only_default_cannot_skip_route_even_when_draft_exists(self):
        self.route.update(member="pro", char_limit=4500)
        self.plan_txt()
        (self.root / "final.txt").write_bytes("牌组名称：test\n牌组简介：\n### 第一章\n题\n---\n答\n===\n".encode())
        for evidence in (None, " ", True):
            with self.subTest(evidence=evidence):
                self.route["delivery_evidence"] = evidence
                row = self.run_next("--offline")
                self.assertEqual(row["stage"], "route")
                self.assertEqual(row["next"]["question"]["id"], "delivery")
                self.assertIn("不能把已有 TXT 当确认", row["next"]["action"])
                self.assertNotIn("argv", row["next"])
        self.route["delivery_evidence"] = "这次只要本地 TXT"
        confirmed = self.run_next("--offline")
        self.assertEqual(confirmed["stage"], "capture")
        self.assertNotIn("question", confirmed["next"])

    def test_route_setup_preserves_selected_route_and_checks_web_member_limit(self):
        for delivery in ("txt-file", "txt-manual", "txt-script"):
            with self.subTest(delivery=delivery):
                self.route.update(delivery=delivery, member="free", char_limit=4500)
                self.assertEqual(self.run_next()["stage"], "member")
                self.route["char_limit"] = 1800
                self.assertEqual(self.run_next()["stage"], "chapter_plan")
                self.route.update(member="pro", char_limit=4500)
                self.assertEqual(self.run_next()["stage"], "chapter_plan")
        self.route = dict(sync="off", delivery="openapi")
        self.assertEqual(self.run_next()["stage"], "source_review")

    def test_pending_style_points_to_preview_before_question_without_reasking_known_style(self):
        self.plan_txt()
        for delivery, next_stage in (("txt-file", "compose"), ("openapi", "docs")):
            with self.subTest(delivery=delivery):
                self.route["delivery"] = delivery
                self.route.pop("style", None)
                row = self.run_next()
                self.assertEqual(row["stage"], "style")
                self.assertIn("先发可打开的模版库 HTML 预览，再问样式", row["next"]["action"])
                for style in ("sample", "deck-first", "designer", "custom"):
                    with self.subTest(style=style):
                        self.route["style"] = style
                        self.assertEqual(self.run_next()["stage"], next_stage)

    def test_local_file_does_not_skip_s0_or_accept_plain_structure_as_delivery(self):
        self.assertEqual(self.run_next(save=False)["stage"], "route")
        self.route["sync"] = "needs_consent"
        self.assertEqual(self.run_next()["stage"], "sync")
        self.route["sync"] = "off"
        self.assertEqual(self.run_next()["stage"], "chapter_plan")
        self.plan_txt()
        txt = self.root / "final.txt"
        txt.write_bytes("牌组名称：test\n牌组简介：\n### 第一章\n题\n---\n答\n===\n".encode())
        row = self.run_next("--width", 360, "--offline")
        self.assertEqual(row["stage"], "capture")
        self.assertIn("--offline", row["next"]["argv"])
        self.assertIn("360", row["next"]["argv"])
        self.assertEqual(self.run_next("--pilot-review-mode", "client", code=2)["stage"], "check_evidence")
        self.route["submission"] = "uncertain"
        self.assertEqual(self.run_next(code=2)["stage"], "readback_only")

    def test_api_resume_preserves_reconciliation_before_write_and_blocks_mixed_routes(self):
        self.route = {"delivery": "openapi", "sync": "off"}
        self.assertEqual(self.run_next()["stage"], "source_review")
        plan, frozen, ledger = setup(self.root)
        self.assertEqual(self.run_next()["stage"], "stage")
        gate.stage(ledger, plan, frozen)
        self.assertEqual(self.run_next("--offline")["stage"], "prewrite_capture")
        self.save("created-receipts.json", {"q2": {"card_id": "created-id"}})
        row = self.run_next(code=2)
        self.assertEqual((row["stage"], row["read_only_keys"]), ("reconcile_external_creates", ["q2"]))
        del self.route["sync"]
        self.assertEqual(self.run_next(code=2)["stage"], "reconcile_external_creates")
        self.route["delivery"] = "txt-file"
        self.assertEqual(self.run_next(code=2)["stage"], "route_conflict")
        (self.root / "delivery-route.json").unlink()
        self.assertEqual(self.run_next(code=2, save=False)["stage"], "reconcile_external_creates")

    def test_media_projection_and_final_are_distinct(self):
        self.plan_txt()
        self.route.update(txt_transport="apkg", target_name="test")
        self.assertEqual(self.run_next()["stage"], "apkg_local_only")
        self.route.update(delivery="txt-manual", packages=["a.apkg"])
        media = self.root / "media"
        media.mkdir()
        (media / "template.txt").write_bytes("### 第一章\n题\n---\n{{IMG_1}}\n===\n".encode())
        (self.root / "a.apkg").write_bytes(b"fixture")
        self.assertEqual(self.run_next()["stage"], "apkg_plan")
        self.save("media/visual-plan.json", self.plan)
        self.assertEqual(self.run_next()["stage"], "apkg_preview")
        subprocess.run([sys.executable, "-B", str(HERE / "txt/cli.py"), "web-media", "plan", "--template",
                        str(media / "template.txt"), "--out", str(media / "preview.txt"), "--target-name", "test"],
                       check=True, capture_output=True)
        self.assertEqual(self.run_next()["stage"], "apkg_capture")
        run = self.root / "run"
        run.mkdir()
        self.assertEqual(self.run_next(code=2)["stage"], "apkg_reconcile")
        local = (media / "preview.txt").read_bytes()
        (run / "filled.txt").write_bytes(local)
        self.assertEqual(self.run_next(code=2)["stage"], "check_evidence")
        (run / "filled.txt").write_bytes(local.replace(b"MemoLocal_IMG_1", b"real-id"))
        (run / "export-001.txt").write_bytes(b"IMG_1\n---\n[Pic#ID/wrong#]\n===\n")
        self.assertEqual(self.run_next(code=2)["stage"], "check_evidence")
        (run / "export-001.txt").write_bytes(b"IMG_1\n---\n[Pic#ID/real-id#]\n===\n")
        self.assertEqual(self.run_next()["stage"], "capture")

    def fixture(self, code):
        subprocess.run([sys.executable, "-B", "-c", "from pathlib import Path\nimport sys\nroot = Path(sys.argv[1])\n" + code,
                        str(self.root)], cwd=HERE / "txt", check=True, capture_output=True)

    def test_excel_checks_projection_and_never_recommends_resubmission(self):
        self.route.update(operation="edit", delivery="txt-script", export_dir="export", edit_dir="batch")
        self.assertEqual(self.run_next()["stage"], "excel_export")
        self.fixture("from test_bulk_edit import staged\nstaged(root)")
        self.assertEqual(self.run_next()["stage"], "excel_plan")
        self.route["delivery"] = "openapi"
        self.assertEqual(self.run_next(code=2)["stage"], "route_conflict")
        self.route["delivery"] = "txt-script"
        self.plan["cards"][0].update(chapter="Excel 待改卡", source_ref="card_a 原章节")
        self.save("batch/visual-plan.json", self.plan)
        self.assertEqual(self.run_next()["stage"], "excel_capture")
        (self.root / "batch/modified.xlsx").write_bytes(b"drift")
        self.assertEqual(self.run_next(code=2)["stage"], "check_evidence")
        self.save("batch/upload-attempt.json", {"status": "uncertain"})
        self.assertEqual(self.run_next(code=2)["stage"], "readback_only")

    def test_excel_images_use_exports_instead_of_importing_relay_txt(self):
        self.route.update(operation="edit", txt_transport="apkg", delivery="txt-manual",
                          export_dir="export", media_dir="plan")
        self.fixture("from test_bulk_edit_images import planned\nplanned(root)")
        self.assertEqual(self.run_next()["stage"], "apkg_packages")
        (self.root / "run").mkdir()
        (self.root / "run/filled.txt").write_text("relay only")
        self.assertEqual(self.run_next(code=2)["stage"], "excel_reconcile")
        (self.root / "run/export-001.txt").write_bytes((self.root / "export-001.txt").read_bytes())
        self.assertEqual(self.run_next()["stage"], "excel_prepare_images")


class SyncTests(unittest.TestCase):
    def test_hidden_old_skill_and_changed_tree(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp).resolve()
            alias = base / "legacy-backup"
            alias.mkdir()
            (alias / "SKILL.md").write_text('---\nname: "memo-txt"\n---\n')
            self.assertEqual(list(check_sync.active_txt(base)), [str(Path("legacy-backup/SKILL.md"))])
            with patch.object(check_sync.subprocess, "run") as ls:
                ls.return_value.stdout = b"legacy-backup/SKILL.md\0"
                before = check_sync.files(base)
                (alias / "SKILL.md").write_text("---\nname: different\n---\n")
                self.assertFalse(list(check_sync.active_txt(base)))
                self.assertNotEqual(before, check_sync.files(base))
            with self.assertRaises(ValueError):
                check_sync.audit([base] * 3)

    def test_bad_forwarder_is_reported_without_running_it(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            folder = root / "memo-txt/scripts"
            folder.mkdir(parents=True)
            (folder / "cli.py").write_text("from pathlib import Path\nPath(__file__).with_suffix('.ran').touch()")
            with self.assertRaisesRegex(ValueError, "incorrect TXT delegation: cli"):
                check_sync.legacy(root)
            self.assertFalse((folder / "cli.ran").exists())
