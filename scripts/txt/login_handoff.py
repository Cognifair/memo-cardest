"""Markji browser login and batch account confirmation; never handles credentials."""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from submission import batch_root
import os
from queue import Empty, Queue
import re
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, time
from urllib.parse import urlsplit
from uuid import uuid4

ACCOUNT_URL = "https://www.markji.com/setting/account"
LOGIN_PATH = "/auth/login"
LOGIN_LANDING = re.compile(r"^https://www\.markji\.com/(?:setting/account|decks)/?(?:[?#].*)?$")
PAGE_TIMEOUT = 15_000
USER_TIMEOUT = 180_000
CHAT_TIMEOUT = 600
CHOICE_EVENT = "markji_account_confirmation_required"
CHOICES = {
    "1": "我确认这个账号是对的，开始导入",
    "2": "这个账号不对，退出旧账号并打开新的登录页",
}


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


@dataclass(frozen=True)
class Account:
    uid: str
    nickname: str


def account_identity(body):
    """Parse the visible account/security section, never browser storage."""
    lines = [s.strip() for s in body.splitlines() if s.strip()]
    if lines.count("账号与安全") != 1 or lines.count("退出登录") != 1:
        raise ValueError("未能识别官网账号设置。")
    start, end = lines.index("账号与安全"), lines.index("退出登录")
    fields = lines[start + 1:end]
    candidates = [i for i, field in enumerate(fields) if re.fullmatch(r"UID(?:[：:\s].*)?", field)]
    if len(candidates) != 1:
        raise ValueError("未能读取唯一 UID。")
    i = candidates[0]
    value = fields[i][3:].strip(" ：:\t") or (fields[i+1] if i+1 < len(fields) else "")
    if not re.fullmatch(r"[0-9]{4,24}", value):
        raise ValueError("UID 不完整，不能开始导入。")
    nickname = lines[start - 1] if start and lines[start - 1] != "账号管理" else ""
    return Account(value, nickname)


READY_STATE = """() => {
  if (location.origin !== 'https://www.markji.com') return false;
  const path = location.pathname.replace(/\\/$/, '');
  if (path === '/auth/login') return document.body ? 'login' : false;
  if (path !== '/setting/account') return false;
  const lines = (document.body?.innerText || '').split(/\\r?\\n/).map(s => s.trim());
  return lines.includes('账号与安全') && lines.some(s => /^UID(?:[：:\\s]|$)/.test(s))
      && lines.includes('退出登录') ? 'account' : false;
}"""


def login_page(url):
    u = urlsplit(url)
    return (u.scheme, u.netloc, u.path.rstrip("/")) == ("https", "www.markji.com", LOGIN_PATH)


def page_state(page):
    return page.wait_for_function(READY_STATE, timeout=PAGE_TIMEOUT).json_value()


def read_identity(page):
    if not account_page(page.url):
        raise ValueError("不在官网账号设置页。")
    identity = account_identity(page.locator("body").inner_text(timeout=PAGE_TIMEOUT))
    if not account_page(page.url):
        raise ValueError("账号设置页已离开。")
    return identity


def open_account(ctx):
    page = ctx.new_page()
    try:
        page.goto(ACCOUNT_URL, wait_until="domcontentloaded", timeout=PAGE_TIMEOUT)
        return page
    except Exception:
        page.close()
        raise


def terminal_replies():
    if sys.stdin is None or not sys.stdin.isatty():
        raise RuntimeError("请用可交互终端启动，等待用户在对话中确认账号；没有开始导入。")
    fd = sys.stdin.fileno()
    replies = Queue(maxsize=1)

    def read_line():
        # Use the raw descriptor so a timed-out reader holds no Python stdin lock.
        line = bytearray()
        try:
            for _ in range(128):
                char = os.read(fd, 1)
                if char == b"\n":
                    replies.put(line.decode("ascii"))
                    return
                if not char:
                    break
                line.extend(char)
        except (OSError, UnicodeError):
            pass
        replies.put(None)

    Thread(target=read_line, daemon=True).start()
    return replies


def emit_account_request(event):
    # Only the live terminal needs the UID; do not include it in the run log.
    print(json.dumps(event, ensure_ascii=False), flush=True)


def ask_import_account(page, account, operation, *, matches):
    request_id = uuid4().hex
    replies = terminal_replies()
    emit_account_request({
        "event": CHOICE_EVENT,
        "request_id": request_id,
        "uid": account.uid,
        "nickname": account.nickname or "未显示",
        "operation": operation,
        "options": CHOICES,
        "confirm_allowed": matches,
        "timeout_seconds": CHAT_TIMEOUT,
    })
    deadline = monotonic() + CHAT_TIMEOUT
    while monotonic() < deadline:
        if page.is_closed() or not account_page(page.url):
            raise RuntimeError("账号设置页已关闭或离开；没有开始导入。")
        try:
            line = replies.get_nowait()
        except Empty:
            page.wait_for_timeout(200)
            continue
        if line is None:
            raise RuntimeError("未收到用户的账号选择；没有开始导入。")
        fields = line.split()
        if len(fields) != 3 or fields[:2] != [request_id, account.uid] or fields[2] not in CHOICES:
            raise RuntimeError("账号选择不属于当前请求；没有开始导入。")
        if fields[2] == "1" and not matches:
            raise RuntimeError("当前账号与指定账号不一致；没有开始导入。")
        return "confirm" if fields[2] == "1" else "switch"
    raise RuntimeError("等待对话中的账号确认超时；没有开始导入。")


def matches_expected(page, identity, expected):
    if not expected or expected == identity.uid:
        return True
    # Preserve existing explicit stable page identifiers; a numeric input is
    # always a UID, not a coincidentally matching nickname.
    if re.fullmatch(r"[0-9]+", expected):
        return False
    labels = page.get_by_text(expected, exact=True).and_(page.locator(":visible"))
    return labels.count() == 1 and labels.is_visible()


def sign_out(page, identity):
    if read_identity(page).uid != identity.uid:
        raise RuntimeError("等待确认期间登录账号发生变化；未退出其他账号，也未开始导入。")
    page.bring_to_front()
    page.get_by_text("退出登录", exact=True).and_(page.locator(":visible")).click(timeout=PAGE_TIMEOUT)
    page.wait_for_function(
        """() => location.origin === 'https://www.markji.com' && (
            location.pathname !== '/setting/account' ||
            !(document.body?.innerText || '').split(/\\r?\\n/).some(s => /^UID(?:[：:\\s]|$)/.test(s.trim()))
        )""", timeout=USER_TIMEOUT)


def fingerprint(*values):
    return sha256(json.dumps(values, ensure_ascii=False).encode("utf-8")).hexdigest()


class BatchAccount:
    """Local identity pin, never a grant to upload, create or submit."""
    lifetime = 24 * 60 * 60

    def __init__(self, path, profile):
        self.path = path
        self.profile = profile
        self.pin = None
        self.fresh = False
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            self.pin = data["account"]
            if not re.fullmatch("[0-9a-f]{64}", self.pin):
                raise ValueError("本批账号记录损坏，停止写入。")
            self.fresh = (profile is not None and profile == data["profile"]
                          and 0 <= time() - data["confirmed_at"] < self.lifetime)

    def matches(self, uid):
        return self.pin is None or self.pin == fingerprint(self.path.stem, uid)

    def save(self, uid):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.pin = fingerprint(self.path.stem, uid)
        self._write(time())

    def invalidate(self):
        self.fresh = False
        if self.pin:
            self._write(0)  # Keep the media owner's UID pinned across re-login.

    def _write(self, timestamp):
        tmp = self.path.with_suffix("." + uuid4().hex)
        try:
            tmp.write_text(json.dumps(dict(account=self.pin, profile=self.profile,
                                           confirmed_at=timestamp)), encoding="utf-8")
            tmp.replace(self.path)
        finally:
            tmp.unlink(missing_ok=True)


def batch_account(source, batch, target, profile):
    root = batch_root(source, batch)
    if root is None:
        return None
    route = json.loads((root / "delivery-route.json").read_text(encoding="utf-8-sig"))
    if route.get("delivery") != "txt-script" or route.get("operation", "new") != "new":
        return None
    if route.get("target_name", target) != target:
        raise ValueError("目标与本批路线不符，未开始写入。")
    stat = root.stat()
    key = fingerprint(os.path.normcase(str(root)), stat.st_dev, stat.st_ino,
                      getattr(stat, "st_birthtime_ns", None), target)
    local = Path(os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME")
                 or Path.home() / ".local" / "share")
    scope = fingerprint(os.path.normcase(str(Path(profile).resolve()))) if profile else None
    return BatchAccount(local / "Memo-TXT" / "batch-accounts" / (key + ".json"), scope)


class ConfirmedImportAccount:
    """An in-process approval, valid only for this Chrome context and UID."""
    def __init__(self, ctx, uid, record, binding=None):
        self.binding = binding
        self.ctx, self.uid, self.record = ctx, uid, record

    def before_write(self, stage):
        page = None
        try:
            page = open_account(self.ctx)
            if page_state(page) != "account" or read_identity(page).uid != self.uid:
                raise ValueError("已确认的 UID 不再匹配。")
        except Exception as exc:
            if self.binding:
                self.binding.invalidate()
            raise RuntimeError(f"{stage}：无法核对已确认的墨墨账号，已停止；未执行本步骤写入。") from exc
        finally:
            if page and not page.is_closed():
                page.close()
        self.record(f"{stage}：本次确认的墨墨 UID 复核一致。")


def confirm_import_account(ctx, operation, *, expected=None, record=print, binding=None):
    """Block until the user approves a live UID; rejection logs out before retrying."""
    page = None
    switching = False
    try:
        while True:
            page = open_account(ctx)
            current = page_state(page)
            if switching and (current != "login" or not login_page(page.url)):
                raise RuntimeError("未能验证旧会话退出，已停止；不会复用该会话导入。")
            if current == "login":
                if binding:
                    binding.invalidate()
                if not login_page(page.url):
                    raise RuntimeError("未定位到墨墨官网登录页。")
                page.bring_to_front()
                record("请在刚打开的墨墨官网手动登录；登录后还要确认账号。")
                page.wait_for_url(LOGIN_LANDING, wait_until="domcontentloaded", timeout=USER_TIMEOUT)
                login_tab = page
                page = open_account(ctx)
                login_tab.close()
                if page_state(page) != "account":
                    raise RuntimeError("重新打开账号设置后仍未登录，已停止；没有开始导入。")
            identity = read_identity(page)
            matches = matches_expected(page, identity, expected)
            if binding:
                matches = matches and binding.matches(identity.uid)
                if matches and binding.fresh and not expected and not switching:
                    guard = ConfirmedImportAccount(ctx, identity.uid, record, binding)
                    guard.before_write("本批账号静默复核")
                    return guard
                binding.invalidate()
                if not matches:
                    record("当前账号与本批或指定账号不一致；请切回原账号，不能跨账号使用中转资源。")
            record("等待用户在对话中确认本次账号；确认前不建组、不上传、不导入。")
            choice = ask_import_account(page, identity, operation, matches=matches)
            if choice == "confirm" and matches:
                # Verify immediately as well as at each subsequent write boundary.
                guard = ConfirmedImportAccount(ctx, identity.uid, record, binding)
                guard.before_write("本次账号确认")
                if binding:
                    binding.save(identity.uid)
                return guard
            if choice != "switch":
                raise RuntimeError("账号未确认，已停止；没有开始导入。")
            page.close()
            page = open_account(ctx)
            if page_state(page) != "account":
                raise RuntimeError("要退出的登录会话已变化；没有开始导入。")
            record("正在退出本脚本使用的旧会话；如官网提示确认退出，请在官网确认。")
            sign_out(page, identity)
            page.close()
            page = None
            switching = True
    except Exception as exc:
        if binding and binding.fresh:
            binding.invalidate()
        if isinstance(exc, RuntimeError):
            raise
        raise RuntimeError("账号确认或重新登录未完成，已停止；没有开始导入。") from exc
    finally:
        if page and not page.is_closed():
            page.close()
