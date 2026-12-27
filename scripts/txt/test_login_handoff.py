from contextlib import redirect_stdout
import importlib.util
from io import StringIO
import json
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlsplit
from unittest.mock import Mock, patch

import login_handoff as login
from login_handoff import ACCOUNT_URL, AccountGuard, account_page


class HandoffTests(unittest.TestCase):
    def test_exact_visible_account_rechecked_before_write(self):
        ctx, record = Mock(), Mock()
        page = ctx.new_page.return_value
        page.url = ACCOUNT_URL
        page.is_closed.return_value = False
        match = page.get_by_text.return_value
        match.count.return_value = 1
        match.is_visible.return_value = True
        guard = AccountGuard(ctx, "测试账号-123", record)
        guard.wait_for_login()
        guard.before_write("测试提交前")
        self.assertEqual(ctx.new_page.call_count, 2)
        page.get_by_text.assert_called_with("测试账号-123", exact=True)
        self.assertEqual(page.close.call_count, 2)

    def test_redirect_or_ambiguous_identity_stops(self):
        ctx = Mock()
        page = ctx.new_page.return_value
        page.get_by_text.return_value.is_visible.return_value = True
        guard = AccountGuard(ctx, "测试账号-123", Mock())
        for url, count in (("https://www.markji.com/auth/login", 1), (ACCOUNT_URL, 2)):
            page.url = url
            page.get_by_text.return_value.count.return_value = count
            with self.assertRaisesRegex(RuntimeError, "未执行本步骤写入"):
                guard.before_write("测试提交前")
        self.assertFalse(account_page("https://www.markji.com.example.invalid/setting/account"))


def visible_account(uid, nickname="模拟账号"):
    return f"账号管理\n{nickname}\n账号与安全\nUID\n{uid}\n手机\n152****0000\n退出登录"


class ImportAccountTests(unittest.TestCase):
    def test_batch_scope_expiry_and_changed_uid(self):
        with TemporaryDirectory() as temp, patch.dict(login.os.environ, LOCALAPPDATA=temp), \
                patch.object(login, "open_account", return_value=Mock()), \
                patch.object(login, "page_state", return_value="account"), \
                patch.object(login, "read_identity", return_value=login.Account("12340001", "甲")) as read, \
                patch.object(login, "ask_import_account", return_value="confirm") as ask:
            def binding(folder="first", profile="normal"):
                root = Path(temp) / folder
                root.mkdir(exist_ok=True)
                txt = root / "draft.txt"
                txt.touch()
                route = root / "delivery-route.json"
                if not route.exists():
                    self.assertIsNone(login.batch_account(txt, None, "deck", profile))
                    route.write_text('{"delivery":"txt-script","target_name":"deck"}', encoding="utf8")
                return login.batch_account(txt, root, "deck", profile)

            def confirm():
                return login.confirm_import_account(Mock(), "导入", record=Mock(), binding=binding())

            confirm()
            self.assertTrue(binding().fresh)
            self.assertFalse(binding("second").fresh)
            self.assertFalse(binding(profile="another").fresh)
            self.assertFalse(binding(profile=None).fresh)
            with patch.object(login, "time", return_value=login.time() + 86401):
                confirm()
            self.assertEqual(ask.call_count, 2)
            read.return_value = login.Account("98760002", "乙")
            with self.assertRaisesRegex(RuntimeError, "账号未确认"):
                confirm()
            self.assertFalse(ask.call_args.kwargs["matches"])
            self.assertFalse(binding().fresh)
            read.return_value = login.Account("12340001", "甲")
            confirm()
            self.assertEqual(ask.call_count, 4)

    def test_identity_requires_one_complete_uid_from_account_section(self):
        self.assertEqual(login.account_identity(visible_account("12340001")),
                         login.Account("12340001", "模拟账号"))
        self.assertEqual(login.account_identity(visible_account("12340001").replace("UID\n", "UID：")),
                         login.Account("12340001", "模拟账号"))
        for text in (visible_account("****0001"), visible_account("12340001").replace("手机", "UID：98760002"),
                     visible_account("12340001").replace("账号与安全", "其他设置"), "UID\n98760002\n退出登录"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                login.account_identity(text)

    def test_rejected_session_must_be_logged_out_before_new_login(self):
        page, opened = Mock(), Mock()
        with patch.object(login, "open_account", opened), patch.object(login, "page_state", return_value="account"), \
                patch.object(login, "read_identity", return_value=login.Account("12340001", "甲")), \
                patch.object(login, "ask_import_account", return_value="switch") as prompt, \
                patch.object(login, "sign_out") as sign_out:
            opened.return_value = page
            with self.assertRaisesRegex(RuntimeError, "未能验证旧会话退出"):
                login.confirm_import_account(Mock(), "导入", record=Mock())
            self.assertEqual(opened.call_count, 3)
            prompt.assert_called_once()
            sign_out.assert_called_once()

    def test_close_or_timeout_does_not_approve(self):
        page = Mock(url=ACCOUNT_URL)
        page.is_closed.return_value = False
        with patch.object(login, "open_account", return_value=page), \
                patch.object(login, "page_state", return_value="account"), \
                patch.object(login, "read_identity", return_value=login.Account("12340001", "甲")), \
                patch.object(login, "ask_import_account", side_effect=TimeoutError), \
                patch.object(login, "sign_out") as sign_out:
            with self.assertRaisesRegex(RuntimeError, "没有开始导入"):
                login.confirm_import_account(Mock(), "导入", record=Mock())
            sign_out.assert_not_called()
            page.close.assert_called_once()

    def test_expected_uid_mismatch_cannot_confirm_even_if_choice_returns_confirm(self):
        page = Mock(url=ACCOUNT_URL)
        with patch.object(login, "open_account", return_value=page), \
                patch.object(login, "page_state", return_value="account"), \
                patch.object(login, "read_identity", return_value=login.Account("12340001", "甲")), \
                patch.object(login, "ask_import_account", return_value="confirm") as prompt:
            with self.assertRaisesRegex(RuntimeError, "账号未确认"):
                login.confirm_import_account(Mock(), "导入", expected="98760002", record=Mock())
            self.assertFalse(prompt.call_args.kwargs["matches"])

    def test_switch_rereads_account_before_exiting_and_never_exits_a_new_uid(self):
        early, fresh = Mock(), Mock()
        with patch.object(login, "open_account", side_effect=[early, fresh]), \
                patch.object(login, "page_state", return_value="account"), \
                patch.object(login, "read_identity", side_effect=[
                    login.Account("12340001", "旧账号"), login.Account("98760002", "新账号")]), \
                patch.object(login, "ask_import_account", return_value="switch"):
            with self.assertRaisesRegex(RuntimeError, "未退出其他账号"):
                login.confirm_import_account(Mock(), "导入", record=Mock())
            fresh.get_by_text.assert_not_called()

    def test_account_and_two_choices_are_returned_to_chat_in_stdout(self):
        page = Mock(url=ACCOUNT_URL)
        page.is_closed.return_value = False
        replies = Queue()
        replies.put("current 12340001 1")
        with patch.object(login, "terminal_replies", return_value=replies), \
                patch.object(login, "uuid4", return_value=Mock(hex="current")), \
                redirect_stdout(StringIO()) as stdout:
            self.assertEqual(login.ask_import_account(page, login.Account("12340001", "模拟账号"),
                                                      "新建并导入三张卡", matches=True), "confirm")
        event = json.loads(stdout.getvalue())
        self.assertEqual(event["event"], "markji_account_confirmation_required")
        self.assertEqual(event["request_id"], "current")
        self.assertEqual(event["nickname"], "模拟账号")
        self.assertEqual(event["uid"], "12340001")
        self.assertEqual(event["operation"], "新建并导入三张卡")
        self.assertEqual(list(event["options"].items()), [
            ("1", "账号正确，开始导入"),
            ("2", "账号错误，切换登录"),
        ])
        page.set_content.assert_not_called()

    def test_wrong_request_uid_plain_digit_or_eof_cannot_approve(self):
        page = Mock(url=ACCOUNT_URL)
        page.is_closed.return_value = False
        for reply in ("previous 12340001 1", "current 98760002 1", "1", None):
            with self.subTest(reply=reply), patch.object(login, "uuid4", return_value=Mock(hex="current")), \
                    patch.object(login, "emit_account_request"):
                replies = Queue()
                replies.put(reply)
                with patch.object(login, "terminal_replies", return_value=replies), \
                        self.assertRaisesRegex(RuntimeError, "没有开始导入"):
                    login.ask_import_account(page, login.Account("12340001", "模拟账号"), "导入", matches=True)

    def test_chat_confirmation_fails_closed_without_tty_or_after_timeout(self):
        with patch.object(login.sys, "stdin", StringIO("1\n")):
            with self.assertRaisesRegex(RuntimeError, "可交互终端"):
                login.terminal_replies()
        with patch.object(login, "terminal_replies", return_value=Queue()), \
                patch.object(login, "emit_account_request"), \
                patch.object(login, "monotonic", side_effect=[0, login.CHAT_TIMEOUT]):
            with self.assertRaisesRegex(RuntimeError, "账号确认超时"):
                login.ask_import_account(Mock(), login.Account("12340001", "模拟账号"), "导入", matches=True)

    @unittest.skipUnless(importlib.util.find_spec("playwright"), "optional Playwright not installed")
    def test_isolated_browser_switch_requires_new_approval_and_rechecks_uid(self):
        from playwright.sync_api import Error, sync_playwright

        who = {"uid": "12340001", "name": "旧账号"}
        trace = []

        def fake_site(route):
            path = urlsplit(route.request.url).path
            def page(html):
                route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)
            if path == "/setting/account" and who["uid"]:
                page("<main>" + "<br>".join(visible_account(who["uid"], who["name"]).splitlines()[:-1])
                     + '</main><a href="/fixture-signout">退出登录</a>')
            elif path == "/setting/account":
                page("<script>location.replace('/auth/login?prevUrl=%2Fsetting%2Faccount')</script>")
            elif path == "/fixture-signout":
                trace.append("signed out")
                who["uid"] = ""
                page("<p>已退出</p>")
            elif path == "/auth/login":
                trace.append("fresh login page")
                page("<p>模拟官网登录</p><script>setTimeout(() => location.href='/fixture-signin', 400)</script>")
            elif path == "/fixture-signin":
                trace.append("signed in")
                who.update(uid="98760002", name="新账号")
                page("<script>location.replace('/decks')</script>")
            elif path == "/decks":
                page("<p>模拟牌库</p>")
            else:
                route.abort()

        with sync_playwright() as driver:
            try:
                browser = driver.chromium.launch(channel="chrome")
            except Error as exc:
                if "not found" in str(exc).lower():
                    self.skipTest("optional Chrome channel not installed")
                raise
            try:
                ctx = browser.new_context(service_workers="block")
                ctx.route("**/*", fake_site)
                replies, requests = Queue(), []
                def reply_in_chat(event):
                    requests.append(event)
                    self.assertEqual(event["uid"], who["uid"])
                    self.assertEqual(event["nickname"], who["name"])
                    self.assertEqual(event["event"], login.CHOICE_EVENT)
                    trace.append(f"asked {event['uid']}")
                    choice = "2" if event["uid"] == "12340001" else "1"
                    replies.put(f"{event['request_id']} {event['uid']} {choice}")
                with patch.object(login, "terminal_replies", return_value=replies), \
                        patch.object(login, "emit_account_request", side_effect=reply_in_chat), \
                        patch.object(login, "USER_TIMEOUT", 4000):
                    guard = login.confirm_import_account(ctx, "新建并导入「测试」 · 3 张卡", record=Mock())
                self.assertEqual(trace, ["asked 12340001", "signed out", "fresh login page",
                                         "signed in", "asked 98760002"])
                self.assertNotEqual(requests[0]["request_id"], requests[1]["request_id"])
                self.assertEqual(guard.uid, "98760002")
                guard.before_write("新建目标前")
                who.update(uid="19200003", name="第三个账号")
                with self.assertRaisesRegex(RuntimeError, "未执行本步骤写入"):
                    guard.before_write("提交 TXT 前")
            finally:
                browser.close()
