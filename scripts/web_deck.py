"""Create or rename a deck through the visible Markji editor."""

import argparse
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urljoin

ORIGIN = "https://www.markji.com"
LIBRARY = ORIGIN + "/decks"
NEW = ORIGIN + "/deck/editor/new"
EDITOR = re.compile(re.escape(ORIGIN) + r"/deck/editor/(?!new$)[A-Za-z0-9_-]+")
PROFILE = Path(os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME")
               or Path.home() / ".local" / "share") / "Memo-TXT" / "MarkjiBrowserProfile"
UNTITLED = "未命名牌组"


def title(value):
    if not value or value != value.strip() or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise argparse.ArgumentTypeError("请输入非空单行牌组名，不要带首尾空白。")
    return value


def editor_url(value):
    if not EDITOR.fullmatch(value):
        raise argparse.ArgumentTypeError("需要 www.markji.com 上具体牌组的编辑链接，不接受 /new。")
    return value


def heading(page, name):
    return page.get_by_role("heading", level=1, name=name, exact=True)


def ready(page, url, name):
    page.goto(url, wait_until="domcontentloaded")
    page.get_by_role("link", name="打开账号管理", exact=True).wait_for()
    heading(page, name).wait_for()
    if page.url != url:
        raise RuntimeError("编辑器地址发生变化，不能确认是指定目标。")


def library(page):
    page.goto(LIBRARY, wait_until="domcontentloaded")
    page.get_by_role("link", name="打开账号管理", exact=True).wait_for()
    page.get_by_text("长按拖动可调整排序及分组", exact=True).wait_for()
    page.locator("app-my-decks .loading-deck-list").wait_for(state="hidden")
    page.locator("app-my-decks .decks-of-folder").wait_for()


def rows(page, name):
    return page.locator("app-my-decks .decks-of-folder a:visible").and_(
        page.get_by_text(name, exact=True))


def apply(page, args, state):
    create = args.command == "create"
    before = UNTITLED if create else args.expect_name
    if create:
        library(page)
        if rows(page, args.name).count():
            raise RuntimeError("当前牌库视图已有同名牌组，未新建。")
    ready(page, NEW if create else args.url, before)
    if not args.commit or args.name == before:
        return {"status": "preview" if not args.commit else "unchanged", "name": args.name}
    heading(page, before).click()
    field = page.get_by_placeholder("请输入标题", exact=True)
    state["attempted"] = True
    field.fill(args.name)
    field.press("Enter")
    heading(page, args.name).wait_for()
    if create:
        direct = page.url if EDITOR.fullmatch(page.url) else None
        library(page)
        match = rows(page, args.name)
        match.first.wait_for()
        if match.count() != 1:
            raise RuntimeError("牌库同名结果不唯一。")
        href = match.get_attribute("href")
        if href:
            url = editor_url(urljoin(LIBRARY, href))
            if direct and direct != url:
                raise RuntimeError("编辑页与牌库记录不一致。")
        elif direct:
            raise RuntimeError("未能把牌库记录绑定到新编辑页。")
        else:
            with page.context.expect_page() as popup:
                match.click()
            opened = popup.value
            heading(opened, args.name).wait_for()
            url = editor_url(opened.url)
            opened.close()
    else:
        url = args.url
    ready(page, url, args.name)
    return {"status": "verified", "operation": args.command, "name": args.name, "url": url}


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, default=PROFILE, help="独立 Chrome 配置")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("login", help="打开独立 Chrome，手动登录后关闭窗口")
    for verb in ("create", "rename"):
        command = commands.add_parser(verb)
        command.add_argument("--name", required=True, type=title)
        command.add_argument("--commit", action="store_true", help="仅获用户对此次写入授权后使用")
        if verb == "rename":
            command.add_argument("--url", required=True, type=editor_url)
            command.add_argument("--expect-name", required=True, type=title)
    args = parser.parse_args(argv)
    if args.command == "create" and args.name == UNTITLED:
        parser.error("新牌组必须有不同于默认标题的名称。")
    return args


def main(argv=None):
    args = parse(argv)
    state = {"attempted": False}
    try:
        profile = args.profile.resolve()
        if any(part.lower() in ("user data", "chrome", "chromium") for part in profile.parts):
            raise RuntimeError("请使用专用配置目录，不要传入日用浏览器配置。")
        login = args.command == "login"
        if not login and not profile.is_dir():
            raise RuntimeError("独立配置不存在，请先执行 login。")
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            context = p.chromium.launch_persistent_context(
                str(profile), channel="chrome", headless=not login, timeout=15_000)
            context.set_default_timeout(12_000)
            try:
                page = context.pages[0] if context.pages else context.new_page()
                if login:
                    page.goto(LIBRARY, wait_until="domcontentloaded")
                    print("请在窗口确认墨墨账号并登录，完成后关闭 Chrome。", file=sys.stderr)
                    context.wait_for_event("close", timeout=0)
                    result = {"status": "login_window_closed"}
                else:
                    result = apply(page, args, state)
            finally:
                context.close()
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception as exc:
        status = "uncertain" if state["attempted"] else "no_write"
        # Don't echo Playwright traces, which can contain page or profile data.
        reason = str(exc) if type(exc) in (RuntimeError, argparse.ArgumentTypeError) else type(exc).__name__
        print(json.dumps({"status": status, "reason": reason}, ensure_ascii=False))
        return 3 if state["attempted"] else 1


if __name__ == "__main__":
    sys.exit(main())
