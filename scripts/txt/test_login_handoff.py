import unittest
from unittest.mock import Mock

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
