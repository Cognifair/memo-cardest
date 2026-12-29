import importlib.util
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import import_txt as tool


SOLID_BADGE_QUESTION = (
    "[T#B,!ffffff,!!36b59d# 2027 冲刺卷一 ][T#B,!36b59d,!!e6f3f0# 论述题 ] "
    "[T#B#1. 简述生物转盘处理污水的原理，说明其优缺点及适用条件。(20分)]"
)


class ImportTxtTests(unittest.TestCase):
    def committed(self, **kwargs):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "batch" / "final.txt"
        path.parent.mkdir()
        path.write_bytes(b"fixture")
        return SimpleNamespace(path=path, txt_sha256=tool.file_sha(path), **kwargs)

    def with_confirmed_account(self, ctx, *args, **kwargs):
        """These tests exercise the import phase after the separate user prompt."""
        return tool.run_import(ctx, *args, guard=Mock(ctx=ctx), **kwargs)

    def test_solid_badge_first_line_reaches_submit_preflight_unchanged(self):
        body = f"### 第一章\n\n{SOLID_BADGE_QUESTION}\n---\n答案"
        with TemporaryDirectory() as folder:
            path = Path(folder) / "deck.txt"
            source = "牌组名称：测试\n牌组简介：\n\n" + body + "\n===\n"
            path.write_text(source, encoding="utf-8")
            self.assertEqual(tool.prepare(path, "free", "测试"), (body, 1))
            self.assertEqual(path.read_text(encoding="utf-8"), source)

    def test_prepare_preserves_styled_headings(self):
        headings = ["[P#H1#章节概念]", "[P#H1,center#[T#B,!36b59d#术语]（定义）]"]
        body = "### 第一章\n\n" + "\n===\n".join(h + "\n---\n答案" for h in headings)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "deck.txt"
            source = "牌组名称：测试\n牌组简介：\n\n" + body + "\n===\n"
            path.write_text(source, encoding="utf-8")
            self.assertEqual(tool.prepare(path, "free", "测试"), (body, 2))
            self.assertEqual(path.read_text(encoding="utf-8"), source)

    def test_readback_detects_swapped_same_title_cards_and_accepts_distinct_bodies(self):
        batch = ["题面\n---\n名词解释", "题面\n---\n简答"]
        tool.verify_batch(["旧卡"], ["旧卡", *batch], batch)
        with self.assertRaisesRegex(ValueError, "有序新增正文"):
            tool.verify_batch(["旧卡"], ["旧卡", *reversed(batch)], batch)
        with self.assertRaisesRegex(ValueError, "有序新增正文"):
            tool.verify_batch(["旧卡"], ["旧卡", batch[0], batch[0]], batch)

    def test_prepare_strips_headers_and_final_separator(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "deck.txt"
            path.write_text("牌组名称：测试\n牌组简介：\n\n### 第一章\n\n问题？\n---\n答案\n===\n", encoding="utf-8-sig")
            self.assertEqual(tool.prepare(path, "free", "测试"),
                             ("### 第一章\n\n问题？\n---\n答案", 1))
            with self.assertRaisesRegex(ValueError, "牌组名"):
                tool.prepare(path, "free", "另一个牌组")

    @patch.object(tool, "library")
    @patch.object(tool, "open_named_editor")
    @patch.object(tool, "import_preview")
    def test_preview_does_not_click_submit(self, preview, editor, library):
        dest = editor.return_value
        dest.url = "https://www.markji.com/deck/editor/test"
        args = SimpleNamespace(target_name="测试", target_url=None, commit=False, no_wait=True)
        ctx = Mock()
        tool.run_import(ctx, args, "问题", 1, record=Mock(), pause=Mock())
        editor.assert_called_once_with(library.return_value, "测试")
        preview.assert_called_once_with(dest, "问题", 1)
        dest.get_by_role.assert_not_called()

    @patch.object(tool, "library")
    @patch.object(tool, "open_named_editor")
    @patch.object(tool, "import_preview")
    @patch.object(tool, "existing_count", return_value=0)
    def test_commit_attempted_once_even_if_dialog_does_not_close(self, baseline, preview, editor, library):
        dest = editor.return_value
        dest.url = "https://www.markji.com/deck/editor/test"
        dest.get_by_text.return_value.wait_for.side_effect = RuntimeError("uncertain")
        args = self.committed(target_name="测试", target_url=None, commit=True)
        with self.assertRaisesRegex(RuntimeError, "不要重跑"):
            self.with_confirmed_account(Mock(), args, "问题", 1, record=Mock(), verify_handoff=Mock())
        with self.assertRaisesRegex(ValueError, "只读核对"):
            self.with_confirmed_account(Mock(), args, "问题", 1, record=Mock(), verify_handoff=Mock())
        dest.get_by_role.return_value.click.assert_called_once_with()

    @patch.object(tool, "library")
    @patch.object(tool, "open_named_editor")
    @patch.object(tool, "import_preview")
    @patch.object(tool, "existing_count", return_value=0)
    @patch.object(tool, "open_editor")
    @patch.object(tool, "export_bodies", return_value=["问题"])
    def test_commit_reopens_deck_for_body_readback(self, export, reopen, baseline, preview, editor, library):
        dest = editor.return_value
        dest.url = "https://www.markji.com/deck/editor/test"
        args = self.committed(target_name="测试", target_url=None, commit=True)
        record = Mock()
        self.with_confirmed_account(Mock(), args, "问题", 1, record=record, verify_handoff=Mock())
        dest.get_by_role.return_value.click.assert_called_once_with()
        reopen.assert_called_once()
        export.assert_called_once_with(reopen.return_value, 1)
        self.assertIn("正文 1/1 一致", record.call_args.args[0])

    @patch.object(tool, "library")
    @patch.object(tool, "open_named_editor")
    @patch.object(tool, "import_preview")
    @patch.object(tool, "existing_count", return_value=0)
    @patch.object(tool, "open_editor")
    @patch.object(tool, "export_bodies")
    def test_styled_batch_keeps_baseline_before_one_submit(self, export, reopen, baseline, preview, editor, library):
        dest = editor.return_value
        dest.url = "https://www.markji.com/deck/editor/test"
        args = self.committed(target_name="测试", target_url=None, commit=True)
        names = list(range(115)) + list(range(15))
        payload = "\n===\n".join(f"[P#H1#[T#B,!36b59d#术语 {name}]]\n---\n答案 {n}" for n, name in enumerate(names))
        export.return_value = tool.card_bodies(payload)
        trace = Mock()
        trace.attach_mock(baseline, "baseline")
        trace.attach_mock(preview, "preview")
        click = dest.get_by_role.return_value.click
        trace.attach_mock(click, "click")
        self.with_confirmed_account(Mock(), args, payload, 130, record=Mock(), verify_handoff=Mock())
        self.assertEqual([entry[0] for entry in trace.mock_calls], ["baseline", "preview", "click"])
        preview.assert_called_once_with(dest, payload, 130)
        baseline.side_effect = ValueError("卡数不可读")
        click.reset_mock()
        with self.assertRaisesRegex(RuntimeError, "未点击导入"):
            self.with_confirmed_account(Mock(), args, payload, 130, record=Mock(), verify_handoff=Mock())
        click.assert_not_called()

    @patch.multiple(tool, library=Mock(), open_named_editor=Mock(), import_preview=Mock(),
                    existing_count=Mock(return_value=1), open_editor=Mock(), export_bodies=Mock())
    def test_append_same_title_distinct_body_is_safe_and_checked(self):
        dest = tool.open_named_editor.return_value
        dest.url = "https://www.markji.com/deck/editor/test"
        baseline, check = Mock(), Mock()
        tool.open_editor.side_effect = [baseline, check]
        args = self.committed(target_name="测试", target_url=None, commit=True)
        old, new = "同名\n---\n旧答案", "同名\n---\n新答案"
        tool.export_bodies.side_effect = [[old], [old, new]]
        self.with_confirmed_account(Mock(), args, new, 1, record=Mock(), verify_handoff=Mock())
        baseline.close.assert_called_once_with()
        tool.import_preview.assert_called_once_with(dest, new, 1)
        dest.get_by_role.return_value.click.assert_called_once_with()
        self.assertEqual([call.args for call in tool.export_bodies.call_args_list], [(baseline, 1), (check, 2)])

        tool.open_editor.side_effect = [baseline]
        tool.export_bodies.side_effect = [[new]]
        dest.get_by_role.return_value.click.reset_mock()
        with self.assertRaisesRegex(ValueError, "完全相同.*未点击导入"):
            self.with_confirmed_account(Mock(), args, new, 1, record=Mock(), verify_handoff=Mock())
        dest.get_by_role.return_value.click.assert_not_called()

    @patch.multiple(tool, library=Mock(), named_folder=Mock(), library_row=Mock(),
                    create_target=Mock(), import_preview=Mock(), open_editor=Mock(), export_bodies=Mock())
    def test_create_guard_and_one_pass_readback(self):
        args = self.committed(target_name="测试", target_url=None, commit=True, create_target=True)
        tool.named_folder.return_value = ("match", "folder")
        with self.assertRaisesRegex(ValueError, "已有同名牌组"):
            self.with_confirmed_account(Mock(), args, "问题", 1, verify_handoff=Mock())
        tool.create_target.assert_not_called()
        tool.named_folder.return_value = None
        tool.library_row.return_value.count.return_value = 0
        page = tool.create_target.return_value
        page.url = "https://www.markji.com/deck/editor/new"
        def saved(*args):
            page.url = "https://www.markji.com/deck/editor/saved"
        page.wait_for_url.side_effect = saved
        tool.export_bodies.return_value = ["问题"]
        ctx = Mock()
        guard = Mock(ctx=ctx)
        tool.run_import(ctx, args, "问题", 1, record=Mock(), verify_handoff=Mock(), guard=guard)
        self.assertEqual([call.args[0] for call in guard.before_write.call_args_list],
                         ["新建目标前", "提交 TXT 前"])
        tool.create_target.assert_called_once()
        page.get_by_role.return_value.click.assert_called_once_with()
        tool.open_editor.assert_called_once_with(ctx, page.url, "测试")

    def test_create_requires_commit_and_disallows_target_url(self):
        base = ["unused.txt", "--target-name", "测试", "--create-target"]
        for args in (base, base + ["--check-only"], base + ["--commit", "--target-url", "https://www.markji.com/deck/editor/test"]):
            with self.assertRaises(SystemExit) as result:
                tool.main(args)
            self.assertEqual(result.exception.code, 2)

    @patch.multiple(tool, library=Mock(), open_named_editor=Mock(), import_preview=Mock(),
                    existing_count=Mock(return_value=0))
    def test_account_change_after_preview_blocks_commit(self):
        dest = tool.open_named_editor.return_value
        dest.url = "https://www.markji.com/deck/editor/test"
        args = self.committed(target_name="测试", target_url=None, commit=True)
        ctx = Mock()
        guard = Mock(ctx=ctx)
        guard.before_write.side_effect = RuntimeError("账号不匹配")
        with self.assertRaisesRegex(RuntimeError, "账号不匹配"):
            tool.run_import(ctx, args, "问题", 1, record=Mock(), guard=guard, verify_handoff=Mock())
        tool.import_preview.assert_called_once_with(dest, "问题", 1)
        guard.before_write.assert_called_once_with("提交 TXT 前")
        dest.get_by_role.assert_not_called()
        self.assertFalse(args.path.with_name("upload-attempt.json").exists())

    @patch.object(tool, "library")
    def test_missing_or_other_browser_approval_blocks_before_library_or_create(self, library):
        ctx = Mock()
        args = self.committed(target_name="测试", target_url=None, commit=True, create_target=True)
        for guard in (None, Mock(ctx=Mock())):
            with self.assertRaisesRegex(ValueError, "没有本次浏览器会话的账号确认"):
                tool.run_import(ctx, args, "问题", 1, guard=guard, verify_handoff=Mock())
        library.assert_not_called()
        self.assertFalse(args.path.with_name("upload-attempt.json").exists())

    @unittest.skipUnless(importlib.util.find_spec("playwright"), "optional Playwright not installed")
    def test_browser_existing_empty_without_counter_submits_and_reads_back_once(self):
        from playwright.sync_api import Error, sync_playwright
        from test_web_media import DEST_PAGE, LIBRARY, SOURCE_PAGE

        target = "https://www.markji.com/deck/editor/known-empty"
        payload = "### 本周复习\n空组的第一张卡\n---\n答案"
        importer = DEST_PAGE.replace("<h1>target</h1>", "", 1).replace("2 张卡片", "1 张卡片").replace(
            "<section id=pane hidden>", "<section id=pane hidden><button>取消导入</button>").replace(
            "document.body.dataset.committed='yes'",
            "fetch('/mock-submit',{method:'POST',body:document.querySelector('.ql-editor').innerText}).then(()=>pane.hidden=true)")
        submitted, exported, events = [], [], []

        def route(request):
            url = request.request.url
            if url == tool.HOME_URL:
                html = LIBRARY
            elif url == target:
                count = f"<span>卡片数：{len(submitted)}</span>" if submitted else ""
                summary = f'<div class="deck-caption-summary">{count}<span>最近更新：刚刚</span></div>'
                html = SOURCE_PAGE.replace("<h1>probe</h1>", f"<h1>target</h1>{summary}") + importer
            elif url == "https://www.markji.com/mock-submit":
                submitted.append(request.request.post_data)
                return request.fulfill(status=200, body="ok")
            elif url == "https://www.markji.com/mock-export":
                exported.append(len(submitted))
                return request.fulfill(status=200, content_type="text/plain; charset=utf-8",
                                       headers={"Content-Disposition": "attachment; filename=readback.txt"},
                                       body="牌组名称：target\n\n" + "\n===\n".join(submitted) + "\n===")
            else:
                return request.abort()
            return request.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)

        with sync_playwright() as driver:
            try:
                browser = driver.chromium.launch(channel="chrome")
            except Error as error:
                if "not found" in str(error).lower():
                    self.skipTest("optional Chrome channel not installed")
                raise
            try:
                ctx = browser.new_context(accept_downloads=True, service_workers="block")
                ctx.route("**/*", route)
                args = self.committed(target_name="target", target_url=target, commit=True)
                handoff = Mock()
                self.with_confirmed_account(ctx, args, payload, 1, record=events.append, verify_handoff=handoff)
                self.assertEqual(submitted, [payload])
                self.assertEqual(exported, [1])  # Empty baseline needs no export; readback still does.
                self.assertEqual(handoff.call_count, 2)
                self.assertIn("0 → 1 张；本批有序正文 1/1 一致", events[-1])

                page = ctx.new_page()
                for heading_details in (
                    "",  # Heading loaded, deck statistics not ready.
                    '<div class="deck-caption-summary"><span>最近更新：</span></div>',
                    '<div class="deck-caption-summary deck-caption-narrow"><span>最近更新：刚刚</span></div>',
                    '<div class="deck-caption-summary"><span hidden>卡片数：2</span><span>最近更新：刚刚</span></div>',
                    '<div class="deck-caption-summary"><span>卡片数：--</span><span>最近更新：刚刚</span></div>',
                ):
                    with self.subTest(heading_details=heading_details):
                        page.set_content(f"<header><h1>target</h1>{heading_details}</header>"
                                         "<main><span>最近更新：刚刚</span></main>")
                        with self.assertRaisesRegex(ValueError, "未能确认目标牌组"):
                            tool.existing_count(page, timeout=250)
            finally:
                browser.close()

    @unittest.skipUnless(importlib.util.find_spec("playwright"), "optional Playwright not installed")
    def test_browser_create_commit_and_read_back_130_cards_without_real_site(self):
        from playwright.sync_api import Error, sync_playwright
        from test_web_media import DEST_PAGE, LIBRARY, NEW_DECK_PAGE, SOURCE_PAGE

        names = list(range(115)) + list(range(15))
        headings = [f"[P#H1#[T#B,!36b59d#术语 {name}]]" for name in names]
        headings[114] = SOLID_BADGE_QUESTION
        payload = "### 第一章\n\n" + "\n===\n".join(
            f"{heading}\n---\n答案 {n}" for n, heading in enumerate(headings))
        with TemporaryDirectory() as folder:
            path = Path(folder) / "deck.txt"
            path.write_text("牌组名称：target\n牌组简介：\n\n" + payload + "\n===\n", encoding="utf-8")
            prepared = tool.prepare(path, "free", "target")
        self.assertEqual(prepared, (payload, 130))
        saved = "https://www.markji.com/deck/editor/saved"
        library_html = LIBRARY.replace(
            "</button>\n<button role=menuitem", '</button><a href="/deck/editor/new" target="_blank">新建空牌组</a>\n<button role=menuitem', 1)
        create_html = NEW_DECK_PAGE + DEST_PAGE.replace("<h1>target</h1>", "", 1).replace(
            'onclick="mode.hidden=false"',
            'onclick="if(this.dataset.clicked)mode.hidden=false;this.dataset.clicked=\'yes\'"', 1).replace(
            "2 张卡片", "130 张卡片").replace(
            "document.body.dataset.committed='yes'",
            "fetch('/mock-submit',{method:'POST',body:document.querySelector('.ql-editor').innerText}).then(()=>location.href='/deck/editor/saved')")
        append_html = DEST_PAGE.replace("<h1>target</h1>", "", 1).replace(
            "2 张卡片", "1 张卡片").replace(
            "document.body.dataset.committed='yes'",
            "fetch('/mock-submit',{method:'POST',body:document.querySelector('.ql-editor').innerText}).then(()=>pane.hidden=true)")
        events = []
        submitted = []
        with sync_playwright() as driver:
            try:
                browser = driver.chromium.launch(channel="chrome")
            except Error as error:
                if "not found" in str(error).lower():
                    self.skipTest("optional Chrome channel not installed")
                raise
            ctx = browser.new_context(accept_downloads=True)
            ctx.set_default_timeout(10_000)

            def route(request):
                url = request.request.url
                if url.endswith("/mock-submit"):
                    submitted.append(request.request.post_data)
                    return request.fulfill(status=200, body="ok")
                if url.endswith("/mock-export"):
                    self.assertIn(len(submitted), (1, 2))
                    return request.fulfill(status=200, content_type="text/plain; charset=utf-8",
                                           headers={"Content-Disposition": "attachment; filename=readback.txt"},
                                           body="牌组名称：target\n牌组简介：\n\n" + "\n===\n".join(submitted) + "\n===")
                readback_html = SOURCE_PAGE.replace("<h1>probe</h1>",
                    f"<h1>target</h1><span>卡片数：{129 + len(submitted)}</span>") + append_html
                return request.fulfill(status=200, content_type="text/html; charset=utf-8",
                    body={tool.HOME_URL: library_html, saved: readback_html,
                          "https://www.markji.com/deck/editor/new": create_html}.get(url, ""))

            ctx.route("**/*", route)
            try:
                args = self.committed(target_name="target", target_url=None, create_target=True, commit=True)
                self.with_confirmed_account(ctx, args, *prepared, record=events.append, verify_handoff=Mock())
                self.assertEqual(len(submitted), 1)
                self.assertIn(SOLID_BADGE_QUESTION, submitted[0].splitlines())
                self.assertEqual(tool.card_bodies(submitted[0]), tool.card_bodies(payload))
                self.assertIn("有序正文 130/130 一致", events[-1])
                args = self.committed(target_name="target", target_url=saved, commit=True)
                additional = "术语 0\n---\n不同答案"
                self.with_confirmed_account(ctx, args, additional, 1, record=events.append, verify_handoff=Mock())
                self.assertEqual(len(submitted), 2)
                self.assertIn("130 → 131 张", events[-1])
                with self.assertRaisesRegex(ValueError, "完全相同.*未点击导入"):
                    self.with_confirmed_account(ctx, args, additional, 1, record=events.append, verify_handoff=Mock())
                self.assertEqual(len(submitted), 2)
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
