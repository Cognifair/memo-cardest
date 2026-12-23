"""Opt-in, fresh Chrome login handoff; never receives login credentials."""
from contextlib import contextmanager
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

ACCOUNT_URL = "https://www.markji.com/setting/account"


def account_page(url):
    info = urlsplit(url)
    return (info.scheme, info.netloc, info.path.rstrip("/")) == (
        "https", "www.markji.com", "/setting/account")


def account_arg(value):
    if not 3 <= len(value) <= 80 or value.strip() != value or any(c in value for c in "\r\n\t"):
        raise ValueError("请提供官网账号设置页上的完整账号标识，不是密码或登录凭据。")
    return value


@contextmanager
def browser_context(driver, profile, *, expected_account=None, headless=False):
    def launch(path):
        return driver.chromium.launch_persistent_context(
            str(path), channel="chrome", headless=headless, accept_downloads=True,
            **({"args": ["--no-first-run", "--disable-sync", "--disable-save-password-bubble"]}
               if expected_account else {}))
    if expected_account and headless:
        raise ValueError("交接登录须使用可见 Chrome。")
    if expected_account:
        with TemporaryDirectory(prefix="memo-txt-login-") as temp:
            ctx = launch(temp)
            try:
                yield ctx
            finally:
                ctx.close()
    else:
        ctx = launch(profile)
        try:
            yield ctx
        finally:
            ctx.close()


class AccountGuard:
    def __init__(self, ctx, expected, record=print):
        self.ctx, self.expected, self.record = ctx, account_arg(expected), record

    def _verify(self, stage, interactive):
        page = self.ctx.new_page()
        try:
            if interactive:
                page.bring_to_front()
                self.record("已打开独立 Chrome；请在官网手动登录。账号核验通过后会自动继续。")
            page.goto(ACCOUNT_URL, wait_until="domcontentloaded", timeout=20_000)
            match = page.get_by_text(self.expected, exact=True)
            match.wait_for(state="visible", timeout=180_000 if interactive else 12_000)
            if not account_page(page.url) or match.count() != 1 or not match.is_visible():
                raise ValueError("网页账号标识不唯一或不在账号设置页。")
        except Exception as exc:
            raise RuntimeError(f"{stage}：未确认预期账号，已停止；未执行本步骤写入。") from exc
        finally:
            if not page.is_closed():
                page.close()
        self.record(f"{stage}：官网账号标识核对通过。")

    def wait_for_login(self):
        self._verify("登录交接", interactive=True)

    def before_write(self, stage):
        self._verify(stage, interactive=False)
