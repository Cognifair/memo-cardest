"""Import a finished MC4 TXT file through Markji's visible web UI."""
import argparse
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from card_limits import limits_for
from submission import Submission
from web_readback import Export, missing_visual, persist, txt_result
from creator_handoff import file_sha, require_txt_receipt, sha
from lint_txt import lint_text
from login_handoff import account_arg, batch_account, browser_context, confirm_import_account
from web_media import (
    DEFAULT_PROFILE, HOME_URL, SLOT, card_bodies, count_pattern, create_target, export_txt,
    has_local_media, import_preview, library, library_row, named_folder, open_editor,
    open_named_editor, preview_text, read_txt, web_url,
)


def export_bodies(page, expected):
    with TemporaryDirectory() as folder:
        path = Path(folder) / "readback.txt"
        export_txt(page, path)
        payload, count = preview_text(read_txt(path))
    if count != expected:
        raise ValueError("官网保留语法导出的卡数和预期不一致。")
    return Export(payload)


def verify_batch(before, after, batch):
    result, _ = txt_result(before, after, batch)
    if result["reason"] == "count":
        raise ValueError("回读总卡数不一致。")
    if not result["verified"]:
        raise ValueError("无法在回读中唯一定位有序新增正文；同名卡也必须逐卡对应。")


def existing_count(page, *, timeout=15_000):
    from playwright.sync_api import TimeoutError as PlaywrightTimeout

    pattern = count_pattern()
    counter = page.locator("header").get_by_text(pattern).and_(page.locator(":visible"))
    # A loaded desktop caption renders the update time even for zero cards,
    # but renders the count only when nonzero. A narrow caption hides even a
    # nonzero count, so it cannot be used to infer an empty deck.
    updated = page.locator("span:visible").filter(has_text=re.compile(r"^\s*(?:最近更新|修改)[：:]\s*\S"))
    full_caption = page.locator("header .deck-caption-summary:not(.deck-caption-narrow):visible").filter(has=updated)
    message = "未能确认目标牌组的卡片数或完整的空牌组状态。"
    try:
        counter.or_(full_caption).first.wait_for(timeout=timeout)
    except PlaywrightTimeout as exc:
        raise ValueError(message) from exc

    counts = counter.all_text_contents()
    if len(counts) == 1 and (match := pattern.search(counts[0])):
        return int(match[1].replace(",", ""))
    if not counts:
        captions = full_caption.all_text_contents()
        # textContent also sees hidden or unparseable count labels.
        if len(captions) == 1 and "卡片数" not in captions[0]:
            return 0
    raise ValueError(message)


def prepare(path, member, target_name, *, raw=None):
    if not path.is_file() or path.suffix.lower() != ".txt":
        raise ValueError("请提供已有的 .txt 文件。")
    text = read_txt(path) if raw is None else raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    limits = limits_for(member)
    result = lint_text(text, char_limit=limits["hard"], warn_limit=limits["soft"])
    for warning in result["warnings"]:
        print(f"第 {warning['line']} 行：{warning['message']}", flush=True)
    if not result["ok"]:
        raise ValueError("TXT 校验失败：" + "；".join(
            f"第 {item['line']} 行 {item['message']}" for item in result["errors"]))
    if result["deck_name"] != target_name:
        raise ValueError("TXT 文件头的牌组名与 --target-name 不同，未打开浏览器。")
    if SLOT.search(text) or has_local_media(text):
        raise ValueError("TXT 仍含本地媒体占位符；本命令不做中转或回填。")
    payload, expected = preview_text(text)
    if expected != result["card_count"]:
        raise ValueError("网页粘贴稿和本地 TXT 的卡数不一致。")
    return payload, expected


def run_import(ctx, args, payload, expected, *, record=print, pause=input, guard=None, verify_handoff=None):
    if args.commit:
        if verify_handoff is None:
            raise ValueError("缺少检查平台写前回执，未开始官网导入。")
        verify_handoff()
        if guard is None or guard.ctx is not ctx:
            raise ValueError("没有本次浏览器会话的账号确认，未开始官网导入。")
    def begin():
        return Submission(args.path, args.txt_sha256, args.target_name, expected, getattr(args, "batch", None))

    lib = library(ctx, HOME_URL)
    creating = getattr(args, "create_target", False)
    if creating:
        if named_folder(lib, args.target_name, 15_000, allow_missing=True) or library_row(lib, args.target_name).count():
            raise ValueError("牌库已有同名牌组，未创建；请核对后指定已有牌组。")
        verify_handoff()
        guard.before_write("新建目标前")
        attempt = begin()
        attempt.mark("create_attempted")
        try:
            dest = create_target(lib, args.target_name)
            attempt.mark("created")
        except Exception as exc:
            attempt.mark("uncertain", operation="create")
            raise RuntimeError("创建结果未确认；请先检查牌库，不要重跑。") from exc
        record(f"已打开新建目标：{args.target_name}，尚未导入。")
    else:
        dest = (open_editor(ctx, args.target_url, args.target_name) if args.target_url
                else open_named_editor(lib, args.target_name))
    url = web_url(dest.url, editor=True)
    if not creating and url.split("?", 1)[0].endswith("/new"):
        raise ValueError("必须选择已有牌组；本命令不新建牌组。")
    record(f"已定位目标牌组：{args.target_name}")
    if args.commit:
        batch = Export(payload)
        try:
            before_count = 0 if creating else existing_count(dest)
            record(f"提交前卡数：{before_count}；尚未点击导入。")
            before = []
            if before_count:
                # Export in a separate editor so an export dialog cannot block import preview.
                baseline = open_editor(ctx, url, args.target_name)
                try:
                    record("正在导出已有正文，核对追加基线。")
                    before = export_bodies(baseline, before_count)
                finally:
                    baseline.close()
        except Exception as exc:
            raise RuntimeError(f"提交前基线未确认，未点击导入：{exc}") from exc
        if set(before).intersection(batch):
            raise ValueError("目标牌组已有与本批完全相同的卡片正文；未点击导入。请核对是否重复提交。")
        record("提交前正文基线已核对，开始网页预览。")
    try:
        dest.bring_to_front()
        import_preview(dest, payload, expected)
    except Exception as exc:
        if creating:
            detail = str(exc).splitlines()
            raise RuntimeError("新建流程已开始，但网页预览未通过；未点击导入。请先检查牌库，不要重跑创建。"
                               + (f" 阶段：{detail[0]}" if detail else "")) from exc
        raise
    record(f"网页预览核对通过：{expected} 张卡。")
    if not args.commit:
        record("未提交。")
        if not args.no_wait:
            pause("可在 Chrome 检查预览；按 Enter 关闭（脚本不会点导入）。")
        return
    verify_handoff()
    guard.before_write("提交 TXT 前")
    if not creating:
        attempt = begin()
    attempt.mark("attempted", before=before_count, editor=url.split("?")[0])
    try:
        dest.get_by_role("button", name="导入", exact=True).click()
        dest.get_by_text("取消导入", exact=True).wait_for(state="hidden", timeout=25_000)
        if creating:
            dest.wait_for_url(re.compile(r"^https://www\.markji\.com/deck/editor/(?!new(?:\?|$))[A-Za-z0-9_-]+(?:\?.*)?$"))
            url = web_url(dest.url, editor=True)
        attempt.mark("submitted", editor=url.split("?")[0])
        record(f"导入面板已关闭，待独立回读：{url}")
        check = open_editor(ctx, url, args.target_name)
        check.locator("header").get_by_text(count_pattern(before_count + expected)).wait_for(timeout=25_000)
        after = export_bodies(check, before_count + expected)
        report, changes = txt_result(before, after, batch)
        if "start" in report:
            missing = missing_visual(getattr(args, "receipt", None), len(batch))
            if missing:
                changes.update({str(i+1): after[report["start"]+i] for i in missing})
                report.update(verified=False, reason="insufficient_evidence", visual_keys=list(changes),
                              matched=len(batch)-len(changes))
        proof = persist(getattr(args, "receipt", None), "txt", report,
                        [list(after), getattr(after, "chapters", [])], changes, fallback=attempt.path.parent)
        attempt.finish(proof, report["verified"])
        if proof:
            record(f"回读回执：{proof}；待视觉复审：{len(changes)} 张")
        verify_batch(before, after, batch)
        if not report["verified"]:
            raise ValueError("写前证据缺失，异常卡待复审。")
    except Exception as exc:
        if attempt.row["status"] not in ("verified", "different"):
            attempt.mark("uncertain", operation="import")
        raise RuntimeError("已尝试提交一次，但提交或正文回读未确认；请先检查牌组，不要重跑。") from exc
    record(f"已独立回读：{before_count} → {before_count + expected} 张；本批有序正文 {expected}/{expected} 一致。")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="成品 TXT 文件路径")
    parser.add_argument("--target-name", required=True, help="目标牌组的准确名称，与文件头一致")
    parser.add_argument("--target-url", help="指定墨墨官网编辑链接；省略则按名称搜索")
    parser.add_argument("--batch", type=Path, help="批次目录；默认从原稿向上定位 delivery-route.json")
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE,
                        help="MC4 独立 Chrome 配置；默认保留旧目录以复用登录态")
    parser.add_argument("--handoff-account", type=account_arg, help="用临时 Chrome 手动登录，并额外核对账号标识；仍须确认本次账号")
    parser.add_argument("--member", choices=["free", "pro"], default="free")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--commit", action="store_true", help="预览通过后提交一次，独立导出核对正文")
    actions.add_argument("--check-only", action="store_true", help="只检查本地文件，不启动浏览器")
    parser.add_argument("--receipt", type=Path, help="当前成品的 txt-import 检查平台回执；--commit 必填")
    parser.add_argument("--no-wait", action="store_true", help="预览成功后立即关闭，不等待 Enter")
    parser.add_argument("--create-target", action="store_true", help="本批委托新建目标并导入时使用，须与 --commit 同用")
    args = parser.parse_args(argv)
    if args.handoff_account and (not args.commit or any(
            arg == "--profile" or arg.startswith("--profile=") for arg in (argv if argv is not None else sys.argv[1:]))):
        parser.error("--handoff-account 须与 --commit 同用，不复用 --profile。")
    if args.create_target and (not args.commit or args.target_url):
        parser.error("--create-target 必须与 --commit 同用，且不能指定 --target-url。")
    if args.commit and not args.receipt:
        parser.error("--commit 必须指定已交接给用户的 --receipt；回执不代替实际提交授权。")
    if args.create_target and (not args.target_name.strip() or args.target_name.strip() != args.target_name
                               or any(c in args.target_name for c in "\r\n")):
        parser.error("新建牌组名称不能为空、不能换行或带首尾空白。")
    if args.target_url:
        web_url(args.target_url, editor=True)
        if args.target_url.split("?", 1)[0].endswith("/new"):
            parser.error("--target-url 必须指向已有牌组。")
    raw = args.path.read_bytes() if args.path.is_file() else None
    payload, expected = prepare(args.path, args.member, args.target_name, raw=raw)
    print(f"本地 TXT 校验通过：{expected} 张卡。", flush=True)

    def current_handoff():
        digest = sha(raw)
        if file_sha(args.path) != digest:
            raise ValueError("TXT 在验收后变化，未继续提交；请重新验收当前文件。")
        return require_txt_receipt(args.receipt, txt_sha=digest, count=expected)

    if args.receipt:
        url, vetted = current_handoff()
        if card_bodies(vetted) != card_bodies(payload):
            raise ValueError("已验收网页粘贴稿与最终 TXT 正文不一致；未打开浏览器。")
        payload = vetted
        print(f"同批检查平台可达：{url}", flush=True)

    def verify_handoff():
        if current_handoff()[1] != payload:
            raise ValueError("已验收网页粘贴稿在准备期间变化，未继续提交。")
    if args.check_only:
        return
    if args.commit:
        args.txt_sha256 = sha(raw)
        Submission(args.path, args.txt_sha256, args.target_name, expected, args.batch)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright, browser_context(
            playwright, args.profile, expected_account=args.handoff_account) as ctx:
        ctx.set_default_timeout(15_000)
        record = lambda event: print(event, flush=True)
        guard = None
        if args.commit:
            action = "新建牌组并导入" if args.create_target else "导入已有牌组"
            binding = batch_account(args.path, args.batch, args.target_name,
                                    None if args.handoff_account else args.profile)
            guard = confirm_import_account(ctx, f"{action}「{args.target_name}」 · {expected} 张卡",
                                           expected=args.handoff_account, record=record, binding=binding)
        run_import(ctx, args, payload, expected, record=record, guard=guard,
                   verify_handoff=verify_handoff if args.commit else None)


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        detail = str(exc).splitlines()
        print(f"停止：{detail[0] if detail else type(exc).__name__}", file=sys.stderr)
        sys.exit(1)
