"""Markji's visible web workflow. No API keys or private endpoints."""

import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import re
import sys
from time import perf_counter
from urllib.parse import urlparse
from creator_handoff import file_sha, fingerprints, require_receipt, require_txt_receipt, sha
from lint_txt import lint_text
from submission import Submission
from login_handoff import account_arg, batch_account, browser_context, confirm_import_account


HOME_URL = "https://www.markji.com/decks"
BUILTIN = re.compile(r"^(?P<kind>IMG|AUD)_[A-Za-z0-9_-]+$")
SLOT = re.compile(r"\{\{((?:IMG|AUD)_[A-Za-z0-9_-]+)\}\}")
TAG = re.compile(r"\[(Pic|Audio)#([^#\r\n]+)#[^\]\r\n]*\]")
LOCAL_MEDIA = "MemoLocal_"
EXCEL_RELAY_PREFIX = "牌组简介：Memo-TXT Excel 换图计划 "
DEFAULT_PROFILE = (Path(os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME")
                        or (Path.home() / ".local" / "share"))
                   / "Memo-TXT" / "MarkjiBrowserProfile")


def web_url(url, editor=False):
    p = urlparse(url)
    path_ok = (re.fullmatch(r"/deck/editor/[A-Za-z0-9_-]+", p.path) if editor
               else p.path.rstrip("/") == "/decks")
    if p.scheme != "https" or p.netloc != "www.markji.com" or not path_ok or p.fragment:
        raise ValueError(f"请使用墨墨官网的{'具体牌组编辑' if editor else '我的牌库'}地址。")
    return url


def read_txt(path):
    return Path(path).read_text(encoding="utf-8-sig")


def new_text(path, text):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        f.write(text)


def card_blocks(text):
    return re.split(r"(?m)^[ \t]*===[ \t]*$", text)


def card_bodies(payload):
    # The audited web paste omits === at chapter boundaries; both spellings
    # still represent a new card. Do not modify any line inside a body.
    blocks = re.split(r"(?m)^(?:[ \t]*===[ \t]*|###[ \t]+[^\n]+)$", payload)
    return [block.strip("\n") for block in blocks if block.strip()]


def media_refs(export):
    refs = {}
    for block in card_blocks(export):
        lines = [x.strip() for x in block.splitlines()
                 if x.strip() and not x.startswith(("牌组名称：", "牌组简介：", "###"))]
        if not lines or not BUILTIN.fullmatch(lines[0]):
            continue
        marker = lines[0]
        tags = list(TAG.finditer(block))
        if marker in refs or len(tags) != 1:
            raise ValueError(f"{marker} 重复，或没有恰好一个媒体标签。")
        tag = tags[0]
        expected = "Pic" if marker.startswith("IMG_") else "Audio"
        ids = re.findall(r"(?:^|,)ID/([^,\s#\[\]]+)(?=,|$)", tag[2])
        if tag[1] != expected or len(ids) != 1 or ids[0].startswith(LOCAL_MEDIA):
            raise ValueError(f"{marker} 的媒体类别或 ID 不符合预期。")
        refs[marker] = tag[0]
    if not refs:
        raise ValueError("没有找到 IMG_ / AUD_ 中转卡和原生媒体标签。")
    return refs


def preview_text(text):
    # Header metadata is for the file, not card content. Trailing === is an
    # export convention and has appeared as visible content on TXT import.
    text = re.sub(r"\A(?:牌组(?:名称|简介)：[^\n]*\n(?:[ \t]*\n)*)+", "", text)
    text = re.sub(r"(?m)^###[ \t]*([^\n]+)$", r"### \1", text)
    text = re.sub(r"(?:\n[ \t]*===[ \t]*)\s*\Z", "", text).strip()
    blocks = card_blocks(text)
    values = [re.sub(r"(?m)^###[ \t]*[^\n]+\n?", "", b).strip() for b in blocks]
    if not text or any(not x for x in values):
        raise ValueError("有空卡片，检查章节和分卡符。")
    return text, len(values)


def fill_refs(template, refs):
    markers = SLOT.findall(template)
    if not markers:
        raise ValueError("模板未包含 {{IMG_...}} 或 {{AUD_...}}。")
    missing = sorted(set(markers) - refs.keys())
    if missing:
        raise ValueError("缺少媒体标签：" + ", ".join(missing))
    for marker in set(markers):
        if marker.startswith("IMG_"):
            slot = "{{" + marker + "}}"
            if any(slot in line and line != slot for line in template.splitlines()):
                raise ValueError(f"{slot} 必须从行首独占一行。")
    result = SLOT.sub(lambda m: refs[m[1]], template)
    if re.search(r"\{\{(?:IMG|AUD)_", result):
        raise ValueError("存在未识别的媒体占位符。")
    return result


def finished_txt(text, target_name):
    if not text.lstrip().startswith("牌组名称："):
        text = f"牌组名称：{target_name}\n牌组简介：\n\n{text}"
    text = text.rstrip("\n") + "\n"
    if not re.search(r"(?m)^===$\n*\Z", text):
        text += "===\n"
    result = lint_text(text)
    if not result["ok"] or result["deck_name"] != target_name:
        raise ValueError("回填/预览稿不符合 TXT 容器，或文件头牌组名与确认目标不符。")
    return text


def apkg_projection(template, target_name):
    # These reserved local bindings are never submitted. Use the original
    # assets and a local media manifest to inspect the exact positions.
    refs = {key: f"[{'Pic' if key.startswith('IMG_') else 'Audio'}#ID/{LOCAL_MEDIA}{key}#]"
            for key in SLOT.findall(template)}
    return finished_txt(fill_refs(template, refs), target_name)


def has_local_media(text):
    return any(re.search(rf"(?:^|,)ID/{LOCAL_MEDIA}", m[2]) for m in TAG.finditer(text))


def check_apkg(path):
    path = path.resolve(strict=True)
    if not path.is_file() or path.suffix.lower() != ".apkg" or path.stat().st_size >= 80_000_000:
        raise ValueError(f"{path.name} 必须是小于 80 MB 的 APKG。")
    return path


def excel_relay_target_sha(url, account_sha):
    return sha(f"{urlparse(url).path}\n{account_sha}".encode("utf-8"))


def verify_excel_relay_scope(template, target_url, account):
    meta = [line for line in template.splitlines() if line.startswith(EXCEL_RELAY_PREFIX)]
    if not meta:
        return  # Ordinary APKG route.
    match = re.fullmatch(re.escape(EXCEL_RELAY_PREFIX) + r"[0-9a-f]{64} ([0-9a-f]{64})", meta[0])
    if (len(meta) != 1 or not match or not target_url or not account
            or match[1] != excel_relay_target_sha(target_url, sha(account.encode("utf-8")))):
        raise ValueError("Excel 换图中转要求 --target-url 和 --handoff-account 匹配冻结换图计划。")


def open_editor(ctx, url, expected=None):
    page = ctx.new_page()
    page.goto(web_url(url, editor=True), wait_until="domcontentloaded")
    heading = page.get_by_role("heading", level=1, name=expected, exact=True) if expected else page.get_by_role("heading", level=1)
    heading.wait_for()
    return page


def library(ctx, url, *, interactive=True):
    from playwright.sync_api import TimeoutError as PlaywrightTimeout

    page = ctx.new_page()
    page.goto(web_url(url), wait_until="domcontentloaded")
    account = page.get_by_role("link", name="打开账号管理")
    if interactive and not account.is_visible():
        print("如网页尚未登录，请在 Playwright 打开的 Chrome 窗口手动登录。", flush=True)
    try:
        account.wait_for(timeout=120_000 if interactive else 10_000)
    except PlaywrightTimeout as exc:
        if interactive:
            raise
        raise RuntimeError("后台未能确认墨墨登录状态；请用同一 --profile 执行 web-media login，确认账号后再试。尚未上传或提交。") from exc
    page.get_by_role("button", name="+ 新建牌组", exact=True).wait_for()
    return page


def library_row(page, name):
    scope = page.locator("app-my-decks .decks-of-folder")
    scope = scope if scope.count() else page
    return scope.locator("a:visible").and_(page.get_by_text(name, exact=True))


FOLDERS = "ul.folders > li.folder-name[folder-id]"
LIBRARY_READY = "长按拖动可调整排序及分组"


def wait_folder_list(page, timeout):
    page.get_by_text(LIBRARY_READY, exact=True).wait_for(timeout=timeout)
    if page.locator("app-my-decks").count():
        page.locator("app-my-decks .loading-deck-list").wait_for(state="hidden", timeout=timeout)
        page.locator("app-my-decks .decks-of-folder").wait_for(timeout=timeout)


def named_folder(page, name, timeout, *, allow_missing=False):
    """Inspect every folder before opening a deck; restore the original view."""
    wait_folder_list(page, timeout)
    folders = page.locator(FOLDERS)
    if not folders.count():
        return None
    original = folders.and_(page.locator(".selected-folder")).get_attribute("folder-id")
    ids = folders.evaluate_all("(items) => items.map(item => item.getAttribute('folder-id'))")
    hits = []

    def select(folder_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", folder_id or ""):
            raise ValueError("无法确认牌库文件夹。")
        tab = page.locator(f'{FOLDERS}[folder-id="{folder_id}"]')
        selected = tab.and_(page.locator(".selected-folder"))
        label = tab.locator("span[folder-id]")
        if not selected.is_visible():
            label.click(timeout=timeout)
        selected.wait_for(timeout=timeout)
        wait_folder_list(page, timeout)
        return label

    try:
        for folder_id in ids:
            tab = select(folder_id)
            hits.extend((folder_id, tab.inner_text()) for _ in range(library_row(page, name).count()))
    finally:
        select(original)
    if len(hits) > 1:
        raise ValueError(f"找到多个同名牌组「{name}」（{'、'.join(label for _, label in hits)}）；请指定编辑页 URL。")
    if not hits:
        if allow_missing:
            return None
        raise ValueError(f"已检查 {len(ids)} 个文件夹，未找到牌组「{name}」。")
    return select, hits[0][0]


def open_named_editor(library_page, name, timeout=15_000):
    match = named_folder(library_page, name, timeout)
    if match:
        select, folder_id = match
        select(folder_id)
    return open_current_editor(library_page, name, timeout)


def open_current_editor(library_page, name, timeout):
    row = library_row(library_page, name)
    row.wait_for(timeout=timeout)
    with library_page.context.expect_page(timeout=15_000) as popup:
        row.click()
    page = popup.value
    page.get_by_role("heading", level=1, name=name, exact=True).wait_for()
    web_url(page.url, editor=True)
    return page


def create_target(library_page, name):
    library_page.bring_to_front()
    library_page.get_by_role("button", name="+ 新建牌组", exact=True).click()
    with library_page.context.expect_page() as popup:
        library_page.get_by_text("新建空牌组", exact=True).click()
    page = popup.value
    page.wait_for_url("https://www.markji.com/deck/editor/new")
    page.get_by_role("heading", level=1, name="未命名牌组", exact=True).click()
    title = page.get_by_placeholder("请输入标题", exact=True)
    title.fill(name)
    title.press("Enter")
    page.get_by_role("heading", level=1, name=name, exact=True).wait_for()
    if title.is_visible():
        page.keyboard.press("Escape")
    if title.is_visible():
        page.mouse.click(15, 90)
    title.wait_for(state="hidden")
    return page


def upload_apkg(page, path, timeout, *, verify_handoff, guard):
    # Select the file, then explicitly confirm the matching APKG dialog.
    if guard is None or guard.ctx is not page.context:
        raise ValueError("没有本次浏览器会话的账号确认，未上传中转 APKG。")
    verify_handoff()
    row = library_row(page, path.stem)
    ready = page.get_by_text("长按拖动可调整排序及分组", exact=True)
    ready.wait_for()
    if row.count():
        raise ValueError(f"当前列表已存在 {path.stem}；为防重复，不上传。可改用 --source-url。")
    page.get_by_role("button", name="+ 新建牌组", exact=True).click()
    with page.expect_file_chooser() as picker:
        page.get_by_role("menuitem", name=re.compile("导入 Anki 牌组")).click()
    verify_handoff()
    guard.before_write("选择中转 APKG 前")
    try:
        picker.value.set_files(str(path))
        dialog = page.get_by_role("dialog").filter(
            has=page.get_by_text("导入 Anki 牌组", exact=True))
        dialog.get_by_text(path.name, exact=True).wait_for(timeout=15_000)
        verify_handoff()
        guard.before_write("提交中转 APKG 前")
        dialog.get_by_role("button", name="导入", exact=True).click()
        return open_current_editor(page, path.stem, timeout)
    except Exception as exc:
        raise RuntimeError(f"{path.name} 已选中，但未确认中转牌组。请先查牌库，不要直接重传。") from exc


def export_txt(page, path, selected_range=None):
    page.locator("header .icondeck_more").click()
    page.get_by_text("导出牌组", exact=True).click()
    page.get_by_text("TXT", exact=True).click()
    dialog = page.get_by_role("dialog").filter(has_text="导出 TXT")
    for name in (("范围" if selected_range else "整个牌组"), "保留语法"):
        radio = dialog.get_by_role("radio", name=name, exact=True)
        if not radio.is_checked():
            dialog.get_by_text(name, exact=True).click()
    if selected_range:
        dialog.get_by_placeholder("如 1,3,5-12").fill(selected_range)
    with page.expect_download() as pending:
        dialog.get_by_role("button", name="导出", exact=True).click()
    download = pending.value
    if not download.suggested_filename.lower().endswith(".txt"):
        raise RuntimeError("官网没有返回 TXT，停止。")
    download.save_as(str(path))


def open_text_import(page):
    from playwright.sync_api import TimeoutError as PlaywrightTimeout

    toggle = page.get_by_role("button", name=re.compile("批量制卡"))
    item = page.get_by_text("从文本导入", exact=True)
    for attempt in range(2):
        try:
            if not item.is_visible():
                toggle.click(timeout=8_000)
                item.wait_for(state="visible", timeout=3_000 if attempt == 0 else 8_000)
            break
        except PlaywrightTimeout as exc:
            if attempt == 1:
                raise RuntimeError("「批量制卡」菜单未展开或未显示「从文本导入」；已停止，未点击最终导入。") from exc
    try:
        item.click(timeout=8_000)
    except PlaywrightTimeout as exc:
        raise RuntimeError("已找到「从文本导入」但未能打开预览；未点击最终导入。") from exc


def import_preview(page, text, count):
    from playwright.sync_api import expect

    open_text_import(page)
    for marker in ("###", "===", "---"):
        radio = page.get_by_role("radio", name=marker, exact=True)
        if not radio.is_checked():
            radio.check()
    editor = page.locator('.ql-editor[contenteditable="true"]:visible')
    # 长稿（数万字）填进富文本编辑器会超过 Playwright 默认 15s，放宽到 120s
    editor.fill(text, timeout=120_000)
    expect(page.get_by_text(re.compile(rf"^\s*{count}\s*张卡片\s*$"))).to_be_visible(timeout=20_000)
    expect(page.get_by_role("button", name="导入", exact=True)).to_be_enabled(timeout=60_000)


_HEADING = re.compile(r"\[P#H1(?:,center)?#(.+)\]")
_HEADING_PART = re.compile(r"\[T#(?:B(?:,![0-9a-fA-F]{6})?|![0-9a-fA-F]{6})#([^\[\]{}<>]+)\]|([^\[\]{}<>]+)")


def visible_submit_title(line):
    """Extract visible text only from known single-line title syntax."""
    heading = _HEADING.fullmatch(line)
    if heading:
        body = heading[1]
        parts = []
        offset = 0
        while offset < len(body):
            part = _HEADING_PART.match(body, offset)
            if not part:
                return ""
            parts.append(part[1] if part[1] is not None else part[2])
            offset = part.end()
        line = "".join(parts)
    elif re.search(r"[\[\]{}<>]", line):
        return ""
    return " ".join(re.sub(r"[\u200b\u00ad]", "", line).split())


def submit_titles(text):
    titles = []
    for index, block in enumerate(card_blocks(text), 1):
        lines = [line.strip() for line in block.splitlines()
                 if line.strip() and not line.startswith("###")]
        line = lines[0] if lines else ""
        title = visible_submit_title(line) if line != "---" else ""
        if not title:
            raise ValueError(f"MC4 TXT 本地提交预检：第 {index} 张的题面首行无法可靠提取可见标题；请去掉 --commit，仅运行预览。")
        titles.append(title)
    return titles


def count_pattern(count=None):
    wanted = r"[0-9][0-9,]*" if count is None else f"(?:{count}|{count:,})"
    return re.compile(rf"^\s*卡片数[：:]\s*({wanted})(?![0-9,])")


def title_match(page, title):
    # A styled heading may render as a heading or a nested inline span, not a p.
    return page.locator("main :visible").and_(page.get_by_text(title, exact=True))


def submit_baseline(page, titles):
    counter = page.locator("header").get_by_text(count_pattern())
    counter.wait_for()
    before = int(count_pattern().search(counter.inner_text())[1].replace(",", ""))
    if any(title_match(page, title).count() for title in dict.fromkeys(titles)):
        raise ValueError("目标页面已发现相同的测试题面；未提交，避免重复。")
    return before


def verify_submitted(ctx, url, name, before, titles, record,
                     *, verify_range=None, verify_path=None, payload=None, new_target=False):
    check = open_editor(ctx, url, name)
    expected = before + len(titles)
    counter = check.locator("header").get_by_text(count_pattern(expected))
    counter.wait_for(timeout=25_000)
    record(f"独立重新打开后，牌组卡数 {before} → {expected}。")
    if verify_range or new_target:
        from tempfile import TemporaryDirectory
        with TemporaryDirectory(dir=verify_path.parent) as folder:
            raw = Path(folder) / "verification.txt"
            export_txt(check, raw, selected_range=verify_range)
            result = read_txt(raw)
            normalized, n = preview_text(result)
            if (n != len(titles) or submit_titles(normalized) != titles
                    or [m[0] for m in TAG.finditer(normalized)] != [m[0] for m in TAG.finditer(payload)]):
                raise ValueError("独立导出的题面或媒体标签与提交文本不一致。")
            new_text(verify_path, result)
        scope = f"第 {verify_range} 张" if verify_range else "新牌组"
        record(f"已从{scope}回读核对题面与完整媒体标签。")
    else:
        for title in titles:
            title_match(check, title).first.wait_for(timeout=8_000)
            record(f"已回读卡片：{title}")
    return check


def parse(argv=None):
    parser = argparse.ArgumentParser(description="墨墨 APKG / TXT 官网自动化；默认只预览。")
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("login", help="打开独立 Chrome 配置，手动登录一次")
    plan = commands.add_parser("plan", help="离线生成带本地媒体编号的写前取证稿；从不上传")
    plan.add_argument("--template", required=True, type=Path)
    plan.add_argument("--target-name", required=True)
    plan.add_argument("--out", required=True, type=Path)
    run = commands.add_parser("run", help="上传或复用中转牌组 → 导出 → 回填 → 网页预览")
    source = run.add_mutually_exclusive_group(required=True)
    source.add_argument("--apkg", action="append", type=Path, help="实际上传，可重复传入")
    source.add_argument("--source-url", action="append", help="复用已经导入的中转牌组，可重复传入")
    source.add_argument("--source-name", action="append", help="从当前牌库列表按准确名称查找中转牌组")
    source.add_argument("--exported-txt", action="append", type=Path, help="复用已经下载的含语法 TXT")
    run.add_argument("--library-url", default=HOME_URL, help="默认我的牌库；也可指定官网文件夹地址")
    run.add_argument("--template", type=Path, required=True)
    target = run.add_mutually_exclusive_group()
    target.add_argument("--target-url", help="目标牌组编辑器完整 URL；不填则跨文件夹按名称查找")
    target.add_argument("--create-target", action="store_true", help="明确授权新建目标牌组；须同时使用 --commit")
    run.add_argument("--target-name", required=True, help="目标牌组准确名称，用于防错")
    run.add_argument("--run-dir", type=Path, required=True, help="新建的结果目录，不能已存在")
    run.add_argument("--upload-timeout", type=int, default=300, help="每包处理等待秒数")
    run.add_argument("--fill-only", action="store_true", help="取中转标签并保存完整成品 TXT；不访问目标编辑器或提交")
    run.add_argument("--apkg-receipt", type=Path, help="本地媒体写前验收回执；--apkg 必填且必须 --fill-only")
    run.add_argument("--batch", type=Path, help="批次目录，默认从中转模板或最终稿向上定位")
    run.add_argument("--final-txt", type=Path, help="上一阶段已回填、已逐卡验收的同一份成品 TXT")
    run.add_argument("--receipt", type=Path, help="--final-txt 对应的 txt-import 回执")
    run.add_argument("--commit", action="store_true", help="预览核对后真的提交一次，并独立回读")
    run.add_argument("--handoff-account", type=account_arg, help="用临时 Chrome 手动登录，并额外核对账号标识；仍须确认本次账号")
    visibility = run.add_mutually_exclusive_group()
    visibility.add_argument("--show-browser", action="store_true", help="显示 Chrome 窗口（默认；兼容旧命令）")
    visibility.add_argument("--headless", action="store_true", help=argparse.SUPPRESS)
    run.add_argument("--verify-range", help="已知新增卡的全牌组序号时，用 N-M 范围导出做独立回读")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse(argv)
    if args.action == "plan":
        new_text(args.out, apkg_projection(read_txt(args.template), args.target_name))
        print("已保存本地媒体预览稿；仅供验收，不可导入。")
        return
    if args.action == "run":
        if args.headless:
            raise ValueError("官网脚本导入必须在可见 Chrome 中确认本次账号；请移除 --headless。")
        if args.handoff_account and (not (args.commit or args.apkg)
                                     or any(arg == "--profile" or arg.startswith("--profile=")
                                            for arg in (sys.argv[1:] if argv is None else argv))):
            raise ValueError("--handoff-account 须用于已授权的可见上传或提交，不复用 --profile。")
        if args.fill_only and (args.commit or args.create_target):
            raise ValueError("--fill-only 不能建目标牌组或提交；请验收回填稿后另行导入。")
        if args.apkg and (not args.fill_only or not args.apkg_receipt):
            raise ValueError("APKG 上传须先有 --apkg-receipt，并用 --fill-only 停在回填；不可同轮导入目标。")
        if args.commit and (not args.final_txt or not args.receipt):
            raise ValueError("--commit 必须绑定上一阶段已验收的 --final-txt 和 --receipt。")
        if args.create_target and not args.commit:
            raise ValueError("--create-target 须在可见 Chrome 中与 --commit 一起使用。")
        if args.create_target and (not args.target_name.strip() or args.target_name.strip() != args.target_name
                                   or any(c in args.target_name for c in "\r\n")):
            raise ValueError("新建牌组名称不能为空、不能换行或带首尾空白。")
        if args.target_url:
            web_url(args.target_url, editor=True)
        web_url(args.library_url)
        template_raw = args.template.read_bytes()
        template = template_raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        if has_local_media(template):
            raise ValueError("本地媒体预览稿不可用于线上导入。")
        range_match = re.fullmatch(r"([1-9][0-9]*)(?:-([1-9][0-9]*))?", args.verify_range or "")
        if args.verify_range and (not args.commit or not range_match):
            raise ValueError("--verify-range 必须与 --commit 一起使用，且格式为 N 或 N-M。")
        files = [check_apkg(p) for p in args.apkg or []]
        if len({p.stem.casefold() for p in files}) != len(files):
            raise ValueError("APKG 文件名（不含后缀）不可重复。")
        if args.create_target and any(p.stem.casefold() == args.target_name.casefold() for p in files):
            raise ValueError("中转与新建目标不能同名。")
        target_path = urlparse(args.target_url).path if args.target_url else None
        if args.target_name in (args.source_name or []):
            raise ValueError("中转牌组与目标牌组不能同名。")
        for url in args.source_url or []:
            if urlparse(web_url(url, editor=True)).path == target_path:
                raise ValueError("中转牌组与目标牌组不能相同。")
        if args.upload_timeout <= 0 or not SLOT.search(template):
            raise ValueError("超时秒数须为正，且模板须含媒体占位符。")
        if files:
            verify_excel_relay_scope(template, args.target_url, args.handoff_account)
            media_projection = apkg_projection(template, args.target_name)
            projection_sha = sha(media_projection.encode("utf-8"))
            projection_count = lint_text(media_projection)["card_count"]

        def verify_apkg():
            inputs = fingerprints([args.template, *files])
            if inputs[0][1] != sha(template_raw):
                raise ValueError("待回填模板在准备期间变化，停止上传。")
            return require_receipt(args.apkg_receipt, purpose="apkg", txt_sha=projection_sha,
                                   count=projection_count, bindings={"files": inputs})

        if files:
            verify_apkg()
        if args.commit:
            final_raw = args.final_txt.read_bytes()
            final_content = final_raw.decode("utf-8-sig")
            final = lint_text(final_content)
            if not final["ok"] or final["deck_name"] != args.target_name or SLOT.search(final_content) or has_local_media(final_content):
                raise ValueError("最终 TXT 必须已回填真实标签且与目标牌组一致。")

        def verify_final():
            if file_sha(args.final_txt) != sha(final_raw):
                raise ValueError("已验收的最终 TXT 有变化，未继续导入。")
            return require_txt_receipt(args.receipt, txt_sha=sha(final_raw), count=final["card_count"])[1]

        if args.commit:
            vetted_paste = verify_final()
            attempt = Submission(args.final_txt, sha(final_raw), args.target_name, final["card_count"], args.batch)

        def recheck_final():
            if verify_final() != vetted_paste:
                raise ValueError("已验收网页粘贴稿在准备期间变化，未继续提交。")
        args.run_dir.mkdir(parents=True, exist_ok=False)
        proof = args.run_dir / "run.log"
        timings = {}
        started = perf_counter()
        def record(event):
            print(event, flush=True)
            with proof.open("a", encoding="utf-8") as f:
                f.write(event + "\n")
        def mark(stage):
            timings[stage] = round(perf_counter() - started, 3)
            record(f"计时 {stage}：{timings[stage]:.3f} 秒（累计）")

        def finish(exports):
            refs = {}
            for dest_file in exports:
                batch = media_refs(read_txt(dest_file))
                duplicate = refs.keys() & batch.keys()
                if duplicate:
                    raise ValueError("不同中转包出现重复编号：" + ", ".join(sorted(duplicate)))
                refs.update(batch)
                record(f"{dest_file.name}：读取 {len(batch)} 个原生标签")
            output = finished_txt(fill_refs(template, refs), args.target_name)
            if args.commit and output.encode("utf-8") != final_raw:
                raise ValueError("重新回填的内容与已验收的最终 TXT 不一致，不建目标牌组或提交。")
            path = args.run_dir / "filled.txt"
            new_text(path, output)
            payload, expected = preview_text(output)
            if not args.fill_only:
                new_text(args.run_dir / "draft-web-paste.txt", payload + "\n")
            mark("export_and_fill")
            if args.fill_only:
                record(f"已生成 {expected} 张卡的完整 {path}；待重新逐卡验收和检查平台交接后再导入。")
            return payload, expected

        if args.fill_only and args.exported_txt:
            finish(args.exported_txt)
            return

    try:
        from playwright.sync_api import sync_playwright
    except ModuleNotFoundError as exc:
        raise RuntimeError("此路线需要当前 Python 环境的 Playwright，以及本机 Chrome。离线 TXT 命令不需要。") from exc
    with sync_playwright() as p, ExitStack() as session:
        account = getattr(args, "handoff_account", None)
        ctx = session.enter_context(browser_context(p, args.profile, expected_account=account))
        ctx.set_default_timeout(15_000)
        try:
            if args.action == "login":
                library(ctx, HOME_URL)
                input("检测到墨墨牌库登录。按 Enter 关闭浏览器并保留此登录状态。")
                return
            guard = None
            if args.commit or files:
                if args.commit:
                    operation = "新建牌组并导入" if args.create_target else "导入已有牌组"
                    scope = f"{operation}「{args.target_name}」 · {final['card_count']} 张卡"
                else:
                    scope = f"上传 {len(files)} 个中转 APKG · 最终目标「{args.target_name}」"
                source = args.final_txt if args.commit else args.template
                binding = batch_account(source, args.batch, args.target_name,
                                        None if account else args.profile)
                guard = confirm_import_account(ctx, scope, expected=account, record=record, binding=binding)
            lib = library(ctx, args.library_url)
            mark("library")
            if args.fill_only:
                dest = None
            elif args.create_target:
                match = named_folder(lib, args.target_name, 15_000, allow_missing=True)
                if match or library_row(lib, args.target_name).count():
                    raise ValueError(f"已存在目标牌组「{args.target_name}」；不重复新建。")
                dest = None
            else:
                dest = (open_editor(ctx, args.target_url, args.target_name) if args.target_url
                        else open_named_editor(lib, args.target_name))
                target_path = urlparse(dest.url).path
                record(f"已确认目标牌组 {args.target_name}：{dest.url}")
                mark("target_ready")
            exports = []
            n = len(files or args.source_url or args.source_name or args.exported_txt)
            for i in range(n):
                dest_file = args.run_dir / f"export-{i+1:03}.txt"
                if args.exported_txt:
                    new_text(dest_file, read_txt(args.exported_txt[i]))
                else:
                    if files:
                        record(f"准备上传 {files[i].name}；中断后先检查官网，勿盲目重试。")
                        lib.bring_to_front()
                        source = upload_apkg(lib, files[i], args.upload_timeout * 1000,
                                             verify_handoff=verify_apkg, guard=guard)
                        mark(f"apkg_{i+1}")
                    elif args.source_name:
                        source = open_named_editor(lib, args.source_name[i])
                    else:
                        source = open_editor(ctx, args.source_url[i])
                    if urlparse(source.url).path == target_path:
                        raise ValueError("中转与目标牌组指向同一编辑页。")
                    record(f"已确认中转牌组 {source.url}")
                    export_txt(source, dest_file)
                exports.append(dest_file)
            payload, expected = finish(exports)
            if args.fill_only:
                return
            if args.commit:
                if card_bodies(vetted_paste) != card_bodies(payload):
                    raise ValueError("已验收的粘贴稿和回填后的正文不一致；不建目标牌组或提交。")
                titles = submit_titles(payload)
                if len(titles) != len(set(titles)) and not (args.create_target or range_match):
                    raise ValueError("媒体路线的同名题面须使用导出回读（--verify-range 或 --create-target）。")
                before = 0 if args.create_target else submit_baseline(dest, titles)
                if range_match:
                    lower = int(range_match[1])
                    upper = int(range_match[2] or range_match[1])
                    if upper - lower + 1 != expected or upper > before + expected:
                        raise ValueError("回读范围须对应本批卡数，且不得超出预计总卡数。")
            if args.create_target:
                recheck_final()
                guard.before_write("新建目标前")
                attempt.mark("create_attempted")
                try:
                    dest = create_target(lib, args.target_name)
                except Exception:
                    attempt.mark("uncertain", operation="create")
                    raise
                attempt.mark("created")
                mark("target_ready")
            dest.bring_to_front()
            import_preview(dest, vetted_paste if args.commit else payload, expected)
            mark("preview")
            if args.commit:
                recheck_final()
                guard.before_write("提交媒体 TXT 前")
                record(f"提交前已确认目标为 {args.target_name}（现有 {before} 张），预览 {expected} 张；仅提交一次。")
                attempt.mark("attempted", before=before, editor=web_url(dest.url, editor=True).split("?")[0])
                try:
                    dest.get_by_role("button", name="导入", exact=True).click()
                    dest.get_by_text("取消导入", exact=True).wait_for(state="hidden", timeout=25_000)
                    if args.create_target:
                        dest.wait_for_url(re.compile(r"^https://www\.markji\.com/deck/editor/(?!new$)[A-Za-z0-9_-]+$"))
                        web_url(dest.url, editor=True)
                    attempt.mark("submitted", editor=web_url(dest.url, editor=True).split("?")[0])
                    mark("submitted")
                    check = verify_submitted(ctx, dest.url, args.target_name, before, titles, record,
                                     verify_range=args.verify_range,
                                     verify_path=args.run_dir / "verified-cards.txt", payload=payload,
                                     new_target=args.create_target)
                    from web_readback import Export, txt_result, persist, missing_visual
                    saved = args.run_dir / "verified-cards.txt"
                    if not (range_match or args.create_target):
                        export_txt(check, saved, selected_range=f"{before+1}-{before+expected}")
                    after = Export(preview_text(read_txt(saved))[0])
                    result, changes = txt_result([], after, Export(vetted_paste))
                    if missing_visual(args.receipt, expected):
                        result.update(verified=False, reason="insufficient_evidence")
                    proof = persist(args.receipt, "txt", result, [list(after), after.chapters], changes,
                                    fallback=attempt.path.parent)
                    attempt.finish(proof, result["verified"])
                    if not result["verified"]:
                        raise ValueError("独立导出正文或章节不符")
                except Exception as exc:
                    if attempt.row["status"] not in ("verified", "different"):
                        attempt.mark("uncertain", operation="import")
                    record("提交或回读未完全确认。不要重跑；先在目标牌组检查是否已产生卡片。")
                    raise RuntimeError("提交或回读结果不完整；未重试。") from exc
                record(f"已回读确认本次导入 {expected} 张卡。")
                mark("verified")
            else:
                record(f"网页预览确认 {expected} 张卡；脚本未点击最终导入。")
                input("这是网页预览，尚未放行导入。按 Enter 关闭。")
        finally:
            session.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"停止：{str(error).splitlines()[0] if str(error) else type(error).__name__}", file=sys.stderr)
        sys.exit(1)
