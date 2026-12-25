"""Markji native Excel bulk edit: export, prepare locally, then one gated upload."""
import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import time
from urllib.parse import urlsplit

import bulk_edit_images as images
from bulk_edit_xlsx import build, json_data, json_read, json_write, need, projection, read_book
from creator_handoff import require_receipt, sha
from submission import excel_result
from import_txt import existing_count
from web_readback import missing_visual, persist
from login_handoff import AccountGuard, account_arg, browser_context
from web_media import DEFAULT_PROFILE, HOME_URL, library, open_editor, open_named_editor, web_url


ORIGINAL = "original.xlsx"
MODIFIED = "modified.xlsx"
PROJECTION = "preview.txt"
BATCH = "batch.json"
IMAGE_PLAN = "image-plan.json"
RELAY_TEMPLATE = "relay-template.txt"
ATTEMPT = "upload-attempt.json"
PURPOSE = "xlsx-edit"
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CONFIRM_WAIT_MS = 20_000
CHANGE_PROMPT = r"^\s*检测到已修改\s*{}\s*张卡片\s*[，,]\s*是否要导入该修改\s*[?？]\s*$"
CHANGE_NOTICE = re.compile(CHANGE_PROMPT.format(r"([0-9]{1,9})"))


def target_url(url):
    parts = urlsplit(web_url(url, editor=True))
    need(parts.path.rsplit("/", 1)[-1] != "new", "Excel 改卡只允许已有牌组。")
    return f"https://www.markji.com{parts.path}"


def target_info(url, name, account):
    need(isinstance(name, str) and name == name.strip() and name and not any(c in name for c in "\r\n"),
         "请输入不含首尾空白和换行的牌组准确名称。")
    return {"editor_url": target_url(url), "name": name, "account_sha256": sha(account_arg(account).encode("utf-8"))}


def target_valid(target):
    need(isinstance(target, dict) and set(target) == {"editor_url", "name", "account_sha256"}
         and isinstance(target["account_sha256"], str) and re.fullmatch(r"[0-9a-f]{64}", target["account_sha256"]),
         "批次缺少已确认的牌组或账号。")
    example = target_info(target["editor_url"], target["name"], "validate-only")
    need(example["editor_url"] == target["editor_url"], "批次的目标 URL 无效。")


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def write_bytes(path, contents):
    with path.open("xb") as stream:
        stream.write(contents)


def snapshot(folder, raw, target, *, card_count=None):
    cards, _ = read_book(raw)
    if card_count is not None:
        need(len(cards) == card_count, "Excel 行数不等于官网显示的卡数；不能用作全牌组基线。")
    folder.mkdir(parents=True, exist_ok=False)
    write_bytes(folder / ORIGINAL, raw)
    json_write(folder / "cards.json", {"schema": 1, "cards": [asdict(card) for card in cards]})
    json_write(folder / "export.json", {"schema": 1, "target": target, "original_sha256": sha(raw),
                                       "exported_cards": len(cards)})
    return {"status": "exported_read_only", "cards": len(cards), "target": target["editor_url"],
            "export_dir": str(folder.resolve())}


def past_export(folder):
    record = json_read(folder / "export.json")
    need(record["schema"] == 1, "不支持此导出记录版本。")
    target_valid(record["target"])
    data = (folder / ORIGINAL).read_bytes()
    need(sha(data) == record["original_sha256"], "官网原件已被修改，请重新导出。")
    return data, record


def prepare(source, edits_path, folder, member):
    original, export = past_export(source)
    edits = json_read(edits_path)
    return stage_batch(folder, original, export["target"], member, build(original, edits, member),
                       {"schema": 1, "edits": edits})


def plan_images(source, request_path, folder):
    original, export = past_export(source)
    request = json_read(request_path)
    selected = images.select(request, read_book(original)[0])
    plan = {"schema": 1, "target": export["target"], "original_sha256": sha(original), "request": request}
    folder.mkdir(parents=True, exist_ok=False)
    json_write(folder / IMAGE_PLAN, plan)
    write_bytes(folder / RELAY_TEMPLATE, images.relay_template(selected, plan))
    return {"status": "planned_locally", "plan_dir": str(folder.resolve()), "slots": images.slots(selected)}


def relay_name(index):
    return f"relay-{index:03}.txt"


def prepare_images(source, plan_folder, exported, folder, member):
    original, export = past_export(source)
    plan = json_read(plan_folder / IMAGE_PLAN)
    need(isinstance(plan, dict) and set(plan) == {"schema", "target", "original_sha256", "request"}
         and type(plan["schema"]) is int and plan["schema"] == 1 and plan["target"] == export["target"]
         and plan["original_sha256"] == sha(original), "换图计划与目标、账号或官网原表不一致。")
    request = plan["request"]
    template = images.relay_template(images.select(request, read_book(original)[0]), plan)
    need((plan_folder / RELAY_TEMPLATE).read_bytes() == template, "本地中转模板与换图计划不匹配。")
    relay = [path.read_bytes() for path in exported]
    built = images.build(original, request, relay, member)
    return stage_batch(folder, original, export["target"], member, built,
                       {"schema": 2, "images": request, "relay_sha256": [sha(data) for data in relay]}, relay)


def stage_batch(folder, original, target, member, built, method, relay=()):
    final, before, after = built
    preview, changes, warnings = projection(target["name"], before, after, member)
    manifest = {**method, "target": target, "member": member,
                "original_sha256": sha(original), "modified_sha256": sha(final), "preview_sha256": sha(preview),
                "total_cards": len(after), "changed_card_ids": [row.card_id for row in changes]}
    folder.mkdir(parents=True, exist_ok=False)
    write_bytes(folder / ORIGINAL, original)
    write_bytes(folder / MODIFIED, final)
    write_bytes(folder / PROJECTION, preview)
    for i, data in enumerate(relay, 1):
        write_bytes(folder / relay_name(i), data)
    json_write(folder / BATCH, manifest)
    return {"status": "prepared_only", "batch_dir": str(folder.resolve()), "total_cards": len(after),
            "changed_cards": len(changes), **({"replaced_images": len(method["images"]["replacements"])} if relay else {}),
            "preview_order": [
                {"card": i, "card_id": row.card_id, "chapter": row.chapter} for i, row in enumerate(changes, 1)],
            "warnings": warnings}


@dataclass(frozen=True)
class Batch:
    target: dict
    before: list
    after: list
    ids: list
    xlsx: bytes
    preview_sha: str
    manifest_sha: str
    image_count: int = 0

    def receipt(self, path):
        return require_receipt(path, purpose=PURPOSE, txt_sha=self.preview_sha, count=len(self.ids),
                               bindings={"files": [[BATCH, self.manifest_sha], [MODIFIED, sha(self.xlsx)]]})


def check(folder, *, account=None):
    manifest_path = folder / BATCH
    raw_manifest = manifest_path.read_bytes()
    manifest = json_data(raw_manifest)
    need(isinstance(manifest, dict) and type(manifest.get("schema")) is int
         and manifest["schema"] in (1, 2), "批次清单版本无效。")
    target = manifest["target"]
    target_valid(target)
    if account is not None:
        need(sha(account_arg(account).encode("utf-8")) == target["account_sha256"], "账号与该批原导出不符。")
    original = (folder / ORIGINAL).read_bytes()
    final = (folder / MODIFIED).read_bytes()
    actual_preview = (folder / PROJECTION).read_bytes()
    need([sha(original), sha(final), sha(actual_preview)] == [manifest["original_sha256"],
         manifest["modified_sha256"], manifest["preview_sha256"]], "原 Excel、定稿 Excel、预览稿或清单已变化，请重新生成并验收。")
    image_count = 0
    if manifest["schema"] == 2:
        hashes = manifest["relay_sha256"]
        need(isinstance(hashes, list) and bool(hashes)
             and all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) for value in hashes),
             "缺少中转原始导出的指纹。")
        relay = [(folder / relay_name(i)).read_bytes() for i in range(1, len(hashes) + 1)]
        need([sha(data) for data in relay] == hashes, "中转原始导出已变化，请重新生成并验收。")
        rebuilt, before, after = images.build(original, manifest["images"], relay, manifest["member"])
        image_count = len(manifest["images"]["replacements"])
    else:
        rebuilt, before, after = build(original, manifest["edits"], manifest["member"])
    preview, changes, _ = projection(target["name"], before, after, manifest["member"])
    ids = [card.card_id for card in changes]
    need(rebuilt == final and preview == actual_preview and manifest["total_cards"] == len(after)
         and ids == manifest["changed_card_ids"], "Excel 与同批只改正文的投影、卡数或范围不匹配。")
    return Batch(target, before, after, ids, final, sha(preview), sha(raw_manifest), image_count)


def assert_target(page, url, name):
    need(target_url(page.url) == url, "当前编辑页与已确认的目标牌组 ID 不同。")
    # The confirmation can hide the editor from accessibility while its heading stays on screen.
    page.get_by_role("heading", level=1, name=name, exact=True, include_hidden=True).and_(
        page.locator(":visible")).wait_for(timeout=15_000)


def bulk_dialog(page):
    export = page.get_by_text("Excel 导出", exact=True)
    scope = page.get_by_role("dialog").filter(has=export)
    if not scope.is_visible():
        page.locator("header").get_by_text("批量修改", exact=True).click()
    scope.wait_for(timeout=15_000)
    scope.get_by_text("Excel 导入", exact=True).wait_for(timeout=15_000)
    return scope


def download_excel(page):
    scope = bulk_dialog(page)
    with page.expect_download(timeout=20_000) as pending:
        scope.get_by_text("Excel 导出", exact=True).click()
    download = pending.value
    need(Path(download.suggested_filename).suffix.lower() == ".xlsx", "官网未返回 Excel .xlsx，已停止。")
    with TemporaryDirectory(prefix="memo-txt-xlsx-download-") as folder:
        path = Path(folder) / ORIGINAL
        download.save_as(str(path))
        return path.read_bytes()


def reread(ctx, target):
    page = open_editor(ctx, target["editor_url"], target["name"])
    try:
        assert_target(page, target["editor_url"], target["name"])
        count = existing_count(page)
        raw = download_excel(page)
        cards, _ = read_book(raw)
        need(len(cards) == count, "回读的 Excel 行数与官网卡数不一致。")
        return cards
    finally:
        page.close()


def matches(expected, observed):
    if [(c.card_id, c.chapter) for c in expected] != [(c.card_id, c.chapter) for c in observed]:
        return {"verified": False, "count": len(observed), "reason": "总数、卡 ID、章节或顺序不一致"}
    ids = [a.card_id for a, b in zip(expected, observed, strict=True) if a.content != b.content]
    return {"verified": not ids, "count": len(observed), "different_card_ids": ids}


class ExcelConfirmationError(RuntimeError):
    """The file may have been selected, but the final confirmation was not clicked."""


def compare_export(folder, batch, actual, receipt=None):
    excel_result(folder, batch.manifest_sha)
    report = matches(batch.after, actual)
    changes = {row.card_id: row.content for row in actual if row.card_id in report.get("different_card_ids", [])}
    if receipt and "different_card_ids" in report:
        missing = missing_visual(receipt, len(batch.ids))
        if missing:
            affected = {batch.ids[i] for i in missing}
            changes.update({row.card_id: row.content for row in actual if row.card_id in affected})
            report.update(verified=False, reason="insufficient_evidence")
    report.update(visual_keys=list(changes), matched=len(actual)-len(changes)
                  if "different_card_ids" in report else 0)
    proof = persist(receipt, "xlsx", report, [asdict(row) for row in actual], changes, folder)
    excel_result(folder, batch.manifest_sha, proof)
    return dict(report, readback_receipt=proof)


def excel_confirmation(page):
    title = page.get_by_text("导入牌组", exact=True).and_(page.locator(":visible"))
    # In a nested dialog, the title's nearest dialog owns the Import button, not its parent.
    return title.locator("xpath=ancestor::*[self::dialog or @role='dialog' or @role='alertdialog'][1]")


def checked_import_button(page, dialog, expected):
    if dialog.count() != 1:
        raise ExcelConfirmationError("官网「导入牌组」确认窗不唯一或已消失")
    notice = dialog.get_by_text(CHANGE_NOTICE).and_(page.locator(":visible"))
    if notice.count() != 1:
        raise ExcelConfirmationError("官网确认窗未识别到唯一的改动张数")
    found = CHANGE_NOTICE.fullmatch(notice.inner_text(timeout=2_000))
    if found is None:
        raise ExcelConfirmationError("官网确认窗的改动张数已变化或不可读")
    actual = int(found[1])
    if actual != expected:
        raise ExcelConfirmationError(f"官网检测到 {actual} 张，本批应为 {expected} 张")
    # Keep the verified notice in the locator used for the final click as well.
    exact_notice = re.compile(CHANGE_PROMPT.format(found[1]))
    button = dialog.filter(has=page.get_by_text(exact_notice).and_(page.locator(":visible"))).get_by_role(
        "button", name="导入", exact=True)
    if button.count() != 1:
        raise ExcelConfirmationError("官网确认窗没有唯一可见的「导入」按钮")
    return button


def choose_upload(page, batch, before_file, before_confirm, *, record):
    from playwright.sync_api import TimeoutError as PlaywrightTimeout

    scope = bulk_dialog(page)
    dialog = excel_confirmation(page)
    need(dialog.count() == 0, "选文件前已存在「导入牌组」确认窗，未选文件。")
    with page.expect_file_chooser(timeout=15_000) as picker:
        scope.get_by_text("Excel 导入", exact=True).click()
    # Selecting the file can write immediately. No path is reread after this guard.
    before_file()
    picker.value.set_files({"name": MODIFIED, "mimeType": MIME, "buffer": batch.xlsx})
    record("已选入同稿 Excel，等待官网校验改动张数。")

    try:
        dialog.first.wait_for(state="visible", timeout=CONFIRM_WAIT_MS)
    except PlaywrightTimeout as exc:
        raise ExcelConfirmationError("选文件后未看到官网「导入牌组」确认窗") from exc
    expected = len(batch.ids)
    checked_import_button(page, dialog, expected)
    record(f"官网确认窗检测到 {expected} 张待修改，与本批一致。")
    try:
        before_confirm()
    except Exception as exc:
        raise ExcelConfirmationError("写前复核未通过（账号、牌组、卡数或同稿回执）") from exc
    checked_import_button(page, dialog, expected).click(timeout=10_000)
    record("已在官网确认窗点击一次「导入」；接下来独立回读。")


def apply(ctx, folder, batch, receipt_path, guard, *, record=print):
    attempt = folder / ATTEMPT
    need(not attempt.exists(), "此批已经尝试上传；只用 readback 核对，禁止重复提交。")
    batch.receipt(receipt_path)
    current = reread(ctx, batch.target)
    need(matches(batch.before, current)["verified"], "目标牌组已变化或非原导出来源；未选文件，重新导出并验收。")
    record("官网牌组全表基线一致。正在核对目标、账户和同批回执，尚未选文件。")
    url, name = batch.target["editor_url"], batch.target["name"]
    page = open_editor(ctx, url, name)

    def guard_upload():
        guard.before_write("Excel 实际上传前")
        assert_target(page, url, name)
        need(existing_count(page) == len(batch.before), "目标卡数已变化，停止上传。")
        fresh = check(folder)
        need(fresh == batch, "当前批次文件发生变化，不继续上传。")
        fresh.receipt(receipt_path)

    attempted_here = False

    def before_file():
        nonlocal attempted_here
        guard_upload()
        json_write(attempt, {"schema": 1, "at": stamp(), "target": url, "batch_sha256": batch.manifest_sha,
                             "status": "attempted_or_uncertain"})
        attempted_here = True

    submission = "unknown"
    try:
        guard_upload()
        choose_upload(page, batch, before_file, guard_upload, record=record)
        submission = "confirmation_clicked"
    except ExcelConfirmationError as exc:
        if not attempted_here:
            raise
        submission = "confirmation_not_clicked"
        record(f"{exc}；未点击确认，只重新导出核对。")
    except Exception:
        if not attempted_here:
            raise
        record("选文件后网页未确认完成，接下来只重新导出核对，不会再上传。")

    # No retries of a write. Retry only the independent visible Excel export.
    try:
        report = None
        for index in range(3):
            if index:
                time.sleep(2)
            actual = reread(ctx, batch.target)
            if matches(batch.after, actual)["verified"]:
                break
        report = dict(compare_export(folder, batch, actual, receipt_path), submission=submission)
        if report["verified"]:
            return {**report, "status": "verified", "changed_cards": len(batch.ids)}
        return {**report, "status": "upload_result_uncertain", "next": "readback only"}
    except Exception as exc:
        raise RuntimeError("已尝试上传，独立回读未完成；不要重传，只运行 readback 核对。") from exc


def parse(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    export = commands.add_parser("export", help="从目标牌组只读导出官方 .xlsx")
    attach = commands.add_parser("attach", help="登记手工下载的官网原件，无浏览器")
    attach.add_argument("xlsx", type=Path)
    for command in (export, attach):
        command.add_argument("--target-name", required=True)
        command.add_argument("--target-url", required=command is attach)
        command.add_argument("--out", type=Path, required=True)
    prep = commands.add_parser("prepare", help="按卡 ID 修改正文并生成候选 Excel 与检查平台投影")
    prep.add_argument("source", type=Path)
    prep.add_argument("--edits", type=Path, required=True)
    prep.add_argument("--out", type=Path, required=True)
    prep.add_argument("--member", choices=("free", "pro"), default="free")
    plan = commands.add_parser("plan-images", help="定位原卡图片并生成本地中转模板，不改 Excel")
    plan.add_argument("source", type=Path)
    plan.add_argument("--replacements", type=Path, required=True)
    plan.add_argument("--out", type=Path, required=True)
    swap = commands.add_parser("prepare-images", help="按中转导出的真实引用生成最终 Excel 与检查平台投影")
    swap.add_argument("source", type=Path)
    swap.add_argument("--plan", type=Path, required=True)
    swap.add_argument("--exported-txt", type=Path, action="append", required=True)
    swap.add_argument("--out", type=Path, required=True)
    swap.add_argument("--member", choices=("free", "pro"), default="free")
    local = commands.add_parser("check", help="只检查本地批次及可选本机回执")
    submit = commands.add_parser("apply", help="明确获批后只上传一次，并重新导出独立核对")
    readback = commands.add_parser("readback", help="按该批目标只读重新导出核对，不上传")
    for command in (local, submit, readback):
        command.add_argument("batch", type=Path)
    for command in (local, submit):
        command.add_argument("--receipt", type=Path, required=command is submit)
    submit.add_argument("--commit", action="store_true", required=True)
    for command in (export, attach, submit, readback):
        command.add_argument("--account", type=account_arg, required=True, help="官网账号设置页的完整识别标识；不是密码")
    for command in (export, submit, readback):
        command.add_argument("--profile", type=Path, default=DEFAULT_PROFILE)
    return cli.parse_args(argv)


def run(args):
    if args.action == "attach":
        need(args.xlsx.suffix.lower() == ".xlsx", "必须提供官网原始 .xlsx。")
        return snapshot(args.out, args.xlsx.read_bytes(), target_info(args.target_url, args.target_name, args.account))
    if args.action == "prepare":
        return prepare(args.source, args.edits, args.out, args.member)
    if args.action == "plan-images":
        return plan_images(args.source, args.replacements, args.out)
    if args.action == "prepare-images":
        return prepare_images(args.source, args.plan, args.exported_txt, args.out, args.member)
    batch = None
    if args.action in ("check", "apply", "readback"):
        batch = check(args.batch, account=getattr(args, "account", None))
    if args.action == "check":
        url = batch.receipt(args.receipt) if args.receipt else None
        return {"status": "checked_only", "changed_cards": len(batch.ids), "preview_url": url}
    if args.action == "apply":
        need(not (args.batch / ATTEMPT).exists(), "此批已尝试上传；只允许 readback。")
        batch.receipt(args.receipt)  # Before launching Chrome or selecting any file.
    if args.action == "export":
        need(not args.out.exists(), "导出目录须是不存在的新目录，不覆盖原件。")
        if args.target_url:
            target_info(args.target_url, args.target_name, args.account)

    from playwright.sync_api import sync_playwright
    def record(event):
        print(event, flush=True)
    with sync_playwright() as pw, browser_context(pw, args.profile) as ctx:
        ctx.set_default_timeout(15_000)
        guard = AccountGuard(ctx, args.account, record)
        guard.wait_for_login()
        if args.action == "export":
            dest = (open_editor(ctx, target_url(args.target_url), args.target_name) if args.target_url
                    else open_named_editor(library(ctx, HOME_URL), args.target_name))
            target = target_info(dest.url, args.target_name, args.account)
            assert_target(dest, target["editor_url"], target["name"])
            count = existing_count(dest)
            return snapshot(args.out, download_excel(dest), target, card_count=count)
        if args.action == "readback":
            report = compare_export(args.batch, batch, reread(ctx, batch.target), args.receipt)
            result = {**report, "status": "verified" if report["verified"] else "not_verified",
                      "changed_cards": len(batch.ids)}
        else:
            result = apply(ctx, args.batch, batch, args.receipt, guard, record=record)
        if batch.image_count:
            result.update(replaced_images=batch.image_count, image_render="not_checked")
        return result


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        result = run(parse())
        print(json.dumps(result, ensure_ascii=True), flush=True)
        return 0 if result.get("verified", True) else 2
    except (Exception, KeyboardInterrupt) as exc:
        details = str(exc).splitlines()
        print(f"停止：{details[0] if details else type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
