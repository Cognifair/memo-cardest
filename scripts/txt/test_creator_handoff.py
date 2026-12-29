from contextlib import contextmanager, nullcontext, redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
import importlib.util
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import Mock, patch

import creator_handoff as gate
import import_txt
import login_handoff as login
import web_media
from test_import_txt import SOLID_BADGE_QUESTION
from test_web_media import TEMPLATE, EXPORT


@contextmanager
def preview(path, *, purpose, text, count, bindings):
    """Synthetic live health endpoint, never contacts Markji or launches Chrome."""
    row = dict(schema=2, purpose=purpose, txt_sha256=gate.sha(text), proof_sha256="1" * 64,
               bindings=bindings, reviewed_cards=count, token="2" * 32, painted_media="3" * 64)
    if purpose == "txt-import":
        archive = path.parent / "synthetic-review-archive"
        for kind in ("receipts", "indices", "records", "captures"):
            (archive / kind).mkdir(parents=True, exist_ok=True)

        def store(kind, data):
            key = gate.sha(data)
            (archive / kind / key).write_bytes(data)
            return key

        cards, records = [], {}
        for number in range(count):
            fingerprint = gate.sha(f"fingerprint-{number}".encode())
            capture = f"synthetic reviewed screenshot {number}".encode()
            png_sha = store("captures", capture)
            key = f"synthetic-card-{number}"
            observation = dict(card=dict(verdict="pass", fingerprint=fingerprint,
                                         seen_png_sha256=[png_sha]))
            observation_sha = store("records", json.dumps(observation, sort_keys=True,
                                                          separators=(",", ":")).encode())
            cards.append(dict(key=key, fingerprint=fingerprint, png_sha256=[png_sha]))
            records[key] = dict(observation=observation_sha)
        index_sha = store("indices", json.dumps(dict(inputChanged=False, cards=cards), sort_keys=True,
                                                  separators=(",", ":")).encode())
        proof = dict(txt_sha256=row["txt_sha256"], phase="prewrite", index=index_sha, records=records,
                     web_paste_sha256=bindings["web_paste_sha256"])
        row["proof_sha256"] = store("receipts", json.dumps(proof, sort_keys=True,
                                                           separators=(",", ":")).encode())
        row["visual_receipt"] = dict(root=str(archive), sha256=row["proof_sha256"])
    scope = {key: row[key] for key in ("purpose", "proof_sha256", "reviewed_cards", "bindings")}
    stamp = gate.sha(json.dumps(scope, sort_keys=True, separators=(",", ":")).encode("ascii"))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200 if self.path == "/handoff-health" else 404)
            self.end_headers()
            self.wfile.write(json.dumps(dict(txt_sha256=row["txt_sha256"], token=row["token"],
                                             media_sha256=row["painted_media"], scope_sha256=stamp)).encode("ascii"))

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        row["preview_url"] = f"http://127.0.0.1:{server.server_port}/"
        path.write_text(json.dumps(row), encoding="utf-8")
        thread = Thread(target=lambda: server.serve_forever(poll_interval=.02), daemon=True)
        thread.start()
        try:
            yield row
        finally:
            server.shutdown()
            thread.join()


class CreatorHandoffTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("playwright"), "optional Playwright not installed")
    def test_relay_then_create_and_import_share_only_the_account(self):
        self.check_relay_and_import(create=True)

    @unittest.skipUnless(importlib.util.find_spec("playwright"), "optional Playwright not installed")
    def test_relay_then_append_into_new_chapter_reuses_account(self):
        self.check_relay_and_import(create=False)

    def check_relay_and_import(self, *, create):
        with TemporaryDirectory() as temp, redirect_stdout(StringIO()), \
                patch.dict(login.os.environ, LOCALAPPDATA=temp), \
                patch.object(login, "open_account", return_value=Mock()), \
                patch.object(login, "page_state", return_value="account"), \
                patch.object(login, "read_identity", return_value=login.Account("12340001", "甲")) as read, \
                patch.object(login, "ask_import_account", return_value="confirm") as prompt, \
                patch.object(web_media, "browser_context", return_value=nullcontext(Mock())), \
                patch.object(web_media, "library"), \
                patch.object(web_media, "upload_apkg", return_value=Mock(url="https://www.markji.com/deck/editor/source")), \
                patch.object(web_media, "export_txt", side_effect=lambda _, p: p.write_bytes(EXPORT.encode())), \
                patch.object(import_txt, "browser_context", return_value=nullcontext(Mock())), \
                patch.object(import_txt, "run_import") as run:
            root = Path(temp) / "batch"
            (root / "media").mkdir(parents=True)
            (root / "delivery-route.json").write_text(json.dumps(dict(
                delivery="txt-script", operation="new", target_name="target")), encoding="utf8")
            template, package = root / "media/template.txt", root / "p.apkg"
            template.write_bytes(TEMPLATE.encode())
            package.write_bytes(b"example")
            receipt = root / "receipt.json"
            with preview(receipt, purpose="apkg", text=web_media.apkg_projection(TEMPLATE, "target").encode(),
                         count=2, bindings={"files": gate.fingerprints([template, package])}):
                web_media.main(["run", "--apkg", str(package), "--template", str(template),
                                "--target-name", "target", "--run-dir", str(root / "run"),
                                "--fill-only", "--apkg-receipt", str(receipt)])
            prompt.assert_called_once()
            run.assert_not_called()
            filled = root / "run/filled.txt"
            paste = root / "web-paste.txt"
            payload, count = import_txt.prepare(filled, "free", "target")
            paste.write_bytes(payload.encode())
            with preview(receipt, purpose="txt-import", text=filled.read_bytes(), count=2,
                         bindings={"web_paste_sha256": gate.file_sha(paste)}):
                argv = [str(filled), "--target-name", "target", "--commit", "--receipt", str(receipt)]
                if create:
                    argv.append("--create-target")
                import_txt.main(argv)
            run.assert_called_once()
            prompt.assert_called_once()
            self.assertEqual(run.call_args.args[1].create_target, create)
            self.assertEqual(run.call_args.args[2:4], (payload, count))
            self.assertEqual(import_txt.Export(payload).chapters, ["默认章节"] * 2)
            guard = run.call_args.kwargs["guard"]
            read.return_value = login.Account("45670002", "乙")
            with self.assertRaisesRegex(RuntimeError, "未执行本步骤写入"):
                guard.before_write("提交 TXT 前")
            self.assertFalse(login.batch_account(filled, root, "target", web_media.DEFAULT_PROFILE).fresh)

    def test_tutorial_only_after_exact_live_handoff(self):
        import subprocess
        import sys
        with TemporaryDirectory() as temp:
            root = Path(temp)
            receipt = root / "txt-import-handoff.json"
            txt = root / "final.txt"
            raw = "牌组名称：测试\n牌组简介：\n### 章\n题\n---\n答\n===\n".encode()
            txt.write_bytes(raw)
            paste = root / "web-paste.txt"
            paste.write_bytes("### 章\n题\n---\n答\n".encode())
            def call(*args):
                return subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("cli.py")),
                                       "deliver", str(txt), "--receipt", str(receipt), *args],
                                      cwd=root, capture_output=True, encoding="utf-8", timeout=10)
            gif = root / "memo-txt-import.gif"
            self.assertNotEqual(call().returncode, 0)
            with preview(receipt, purpose="txt-import", text=raw, count=1,
                         bindings={"web_paste_sha256": gate.file_sha(paste)}) as record:
                txt.write_bytes(raw + b"\n")
                self.assertNotEqual(call().returncode, 0)
                txt.write_bytes(raw)
                self.assertFalse(gif.exists())
                without_visual = dict(record)
                without_visual.pop("visual_receipt")
                receipt.write_text(json.dumps(without_visual), encoding="utf-8")
                self.assertNotEqual(call("--no-guide").returncode, 0)
                receipt.write_text(json.dumps(record), encoding="utf-8")
                omitted = call("--no-guide")
                self.assertEqual(omitted.returncode, 0, omitted.stderr)
                self.assertNotIn("交付自检", omitted.stdout)
                self.assertFalse(gif.exists())
                ok = call()
                self.assertEqual(ok.returncode, 0, ok.stderr)
                self.assertIn(record["preview_url"], ok.stdout.splitlines()[0])
                self.assertTrue(gif.read_bytes().startswith(b"GIF"))
                self.assertIn("交付自检", ok.stdout)
                visual_receipt = record["visual_receipt"]
                proof = json.loads((Path(visual_receipt["root"]) / "receipts" /
                                    visual_receipt["sha256"]).read_bytes())
                index = json.loads((Path(visual_receipt["root"]) / "indices" / proof["index"]).read_bytes())
                capture_path = Path(visual_receipt["root"]) / "captures" / index["cards"][0]["png_sha256"][0]
                capture = capture_path.read_bytes()
                capture_path.unlink()
                self.assertNotEqual(call("--no-guide").returncode, 0)
                capture_path.write_bytes(capture)
                paste.write_bytes(b"changed")
                self.assertNotEqual(call().returncode, 0)
                paste.write_bytes("### 章\n题\n---\n答\n".encode())
            self.assertNotEqual(call().returncode, 0)

    def test_missing_stale_or_dead_txt_gate_stops_before_browser_and_has_offline_check(self):
        with TemporaryDirectory() as temp, redirect_stdout(StringIO()), redirect_stderr(StringIO()), \
                patch.object(import_txt, "browser_context") as browser:
            root = Path(temp)
            txt, receipt, paste = (root / name for name in ("deck.txt", "receipt.json", "web-paste.txt"))
            original = "牌组名称：target\n牌组简介：\n### 章\n题面\n---\n答案\n===\n".encode()
            txt.write_bytes(original)
            raw_paste = "\n\n### 章\n题面\n---\n答案\n\n".encode()
            paste.write_bytes(raw_paste)
            base = [str(txt), "--target-name", "target"]
            cmd = [*base, "--create-target", "--commit", "--receipt", str(receipt)]
            import_txt.main([*base, "--check-only"])
            with self.assertRaises(SystemExit):
                import_txt.main(cmd[:-2])
            with preview(receipt, purpose="txt-import", text=original, count=1,
                         bindings={"web_paste_sha256": gate.sha(raw_paste)}) as row:
                import_txt.main([*base, "--check-only", "--receipt", str(receipt)])
                stripped = dict(row)
                del stripped["visual_receipt"]
                receipt.write_text(json.dumps(stripped), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "视觉回执"):
                    import_txt.main(cmd)
                receipt.write_text(json.dumps(row), encoding="utf-8")
                txt.write_bytes(original + b"\n")
                with self.assertRaisesRegex(ValueError, "不匹配"):
                    import_txt.main(cmd)
                txt.write_bytes(original)
                paste.write_bytes(raw_paste + b"\n")
                with self.assertRaisesRegex(ValueError, "不匹配"):
                    import_txt.main(cmd)
                paste.write_bytes(raw_paste)
                receipt.write_text(json.dumps(dict(row, proof_sha256="a" * 64)), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "不可访问"):
                    import_txt.main(cmd)
                receipt.write_text(json.dumps(row), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "不可访问"):
                import_txt.main(cmd)
            browser.assert_not_called()

    @unittest.skipUnless(importlib.util.find_spec("playwright"), "optional Playwright not installed")
    def test_commit_passes_exact_audited_multichapter_paste_with_solid_badge(self):
        with TemporaryDirectory() as temp, redirect_stdout(StringIO()), \
                patch.object(import_txt, "browser_context", return_value=nullcontext(Mock())), \
                patch.object(import_txt, "confirm_import_account") as approval, \
                patch.object(import_txt, "run_import") as run:
            root = Path(temp)
            txt, receipt, paste = (root / name for name in ("deck.txt", "receipt.json", "web-paste.txt"))
            audited = f"\n\n### 第一章\n{SOLID_BADGE_QUESTION}\n---\n答案一\n\n### 第二章\n第二题\n---\n答案二\n\n"
            original = ("牌组名称：target\n牌组简介：\n" + audited.lstrip("\n").replace(
                "\n\n### 第二章", "\n===\n### 第二章").rstrip("\n") + "\n===\n").encode()
            txt.write_bytes(original)
            paste.write_bytes(audited.encode())
            with preview(receipt, purpose="txt-import", text=original, count=2,
                         bindings={"web_paste_sha256": gate.file_sha(paste)}):
                argv = [str(txt), "--target-name", "target", "--commit", "--receipt", str(receipt)]
                approval.side_effect = RuntimeError("用户关闭账号确认页")
                with self.assertRaisesRegex(RuntimeError, "关闭账号确认页"):
                    import_txt.main([*argv, "--create-target"])
                run.assert_not_called()
                self.assertFalse((root / "upload-attempt.json").exists())
                approval.side_effect = None
                import_txt.main(argv)
                self.assertEqual(approval.call_count, 2)
                self.assertIn("2 张卡", approval.call_args.args[1])
                self.assertIs(run.call_args.kwargs["guard"], approval.return_value)
                self.assertEqual(run.call_args.args[2:4], (audited, 2))
                self.assertEqual(import_txt.card_bodies(audited),
                                 [f"{SOLID_BADGE_QUESTION}\n---\n答案一", "第二题\n---\n答案二"])
                self.assertEqual(txt.read_bytes(), original)
                check = run.call_args.kwargs["verify_handoff"]
                txt.write_bytes(original + b"\n")
                with self.assertRaisesRegex(ValueError, "变化"):
                    check()

    def test_platform_lost_after_web_preview_does_not_click_commit(self):
        editor = Mock(url="https://www.markji.com/deck/editor/test")
        with patch.object(import_txt, "library"), patch.object(import_txt, "open_named_editor", return_value=editor), \
                patch.object(import_txt, "existing_count", return_value=0), patch.object(import_txt, "import_preview") as view:
            args = Mock(commit=True, create_target=False, target_url=None)
            check = Mock(side_effect=[None, ValueError("平台失效")])
            ctx = Mock()
            with self.assertRaisesRegex(ValueError, "平台失效"):
                import_txt.run_import(ctx, args, "题面", 1, guard=Mock(ctx=ctx),
                                      verify_handoff=check, record=Mock())
            view.assert_called_once()
            editor.get_by_role.assert_not_called()

    def test_apkg_requires_receipt_and_cannot_bundle_final_submit(self):
        with TemporaryDirectory() as temp, patch.object(web_media, "browser_context") as browser:
            root = Path(temp)
            template, package, receipt = (root / name for name in ("template.txt", "p.apkg", "handoff.json"))
            template.write_bytes(TEMPLATE.encode())
            package.write_bytes(b"synthetic package bytes")
            base = ["run", "--apkg", str(package), "--template", str(template), "--target-name", "target",
                    "--run-dir", str(root / "result")]
            with self.assertRaisesRegex(ValueError, "apkg-receipt"):
                web_media.main(base)
            with self.assertRaisesRegex(ValueError, "不能建"):
                web_media.main([*base, "--fill-only", "--commit", "--apkg-receipt", str(receipt)])
            projection = web_media.apkg_projection(TEMPLATE, "target").encode()
            with preview(receipt, purpose="apkg", text=projection, count=2,
                         bindings={"files": gate.fingerprints([template, package])}):
                package.write_bytes(b"changed after review")
                with self.assertRaisesRegex(ValueError, "不匹配"):
                    web_media.main([*base, "--fill-only", "--apkg-receipt", str(receipt)])
            browser.assert_not_called()

    @unittest.skipUnless(importlib.util.find_spec("playwright"), "optional Playwright not installed")
    def test_apkg_with_live_match_only_fills_full_txt_and_never_touches_target(self):
        with TemporaryDirectory() as temp, redirect_stdout(StringIO()):
            root = Path(temp)
            template, package, receipt = (root / name for name in ("template.txt", "p.apkg", "handoff.json"))
            template.write_bytes(TEMPLATE.encode())
            package.write_bytes(b"synthetic package bytes")
            projection = web_media.apkg_projection(TEMPLATE, "target").encode()
            run_dir = root / "run"
            with preview(receipt, purpose="apkg", text=projection, count=2,
                         bindings={"files": gate.fingerprints([template, package])}), \
                    patch.object(web_media, "browser_context", return_value=nullcontext(Mock())), \
                    patch.object(web_media, "confirm_import_account") as approval, \
                    patch.object(web_media, "library"), \
                    patch.object(web_media, "upload_apkg", return_value=Mock(url="https://www.markji.com/deck/editor/source")) as up, \
                    patch.object(web_media, "export_txt", side_effect=lambda _, p: p.write_bytes(EXPORT.encode())), \
                    patch.object(web_media, "open_named_editor") as open_target, \
                    patch.object(web_media, "create_target") as create, patch.object(web_media, "import_preview") as view:
                web_media.main(["run", "--apkg", str(package), "--template", str(template), "--target-name", "target",
                                "--run-dir", str(run_dir), "--fill-only", "--apkg-receipt", str(receipt)])
                up.assert_called_once()
                approval.assert_called_once()
                self.assertIn("1 个中转 APKG", approval.call_args.args[1])
                self.assertIs(up.call_args.kwargs["guard"], approval.return_value)
                for callback in (open_target, create, view):
                    callback.assert_not_called()
                filled = run_dir / "filled.txt"
                self.assertIn(b"[Pic#ID/abcAz#]", filled.read_bytes())
                self.assertNotIn(b"MemoLocal_", filled.read_bytes())
                self.assertFalse((run_dir / "web-paste.txt").exists())
                self.assertEqual(import_txt.prepare(filled, "free", "target")[1], 2)

    def test_local_projection_cannot_be_imported_and_exported_touches_no_browser(self):
        with TemporaryDirectory() as temp, redirect_stdout(StringIO()), patch.object(web_media, "browser_context") as browser:
            root = Path(temp)
            template, source, projection = (root / name for name in ("template.txt", "export.txt", "probe.txt"))
            template.write_bytes(TEMPLATE.encode())
            source.write_bytes(EXPORT.encode())
            web_media.main(["plan", "--template", str(template), "--target-name", "target", "--out", str(projection)])
            self.assertIn(b"MemoLocal_IMG_001", projection.read_bytes())
            with self.assertRaisesRegex(ValueError, "本地媒体占位符"):
                import_txt.prepare(projection, "free", "target")
            run_dir = root / "run"
            web_media.main(["run", "--exported-txt", str(source), "--template", str(template),
                            "--target-name", "target", "--run-dir", str(run_dir), "--fill-only"])
            self.assertIn(b"[Audio#ID/defZz#]", (run_dir / "filled.txt").read_bytes())
            browser.assert_not_called()
