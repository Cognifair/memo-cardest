"""Offline progress for website batches. Never opens a browser or submits an operation."""
from datetime import date

import bulk_edit
import web_media
import check_txt_visual as visual
import txt_batch
from card_limits import limits_for
from lint_txt import lint_text


def folder(base, route, name, default):
    value = route.get(name, default)
    visual.need(visual.nonblank(value), f"{name} 需要本批目录")
    path = (base / value).resolve()
    visual.need(path.is_relative_to(base), f"{name} 必须位于本批目录内")
    return path


def projection(args, route, location, preview, purpose, inputs, count):
    """Use a separate G4 plan for each projection; never reuse a relay receipt as final."""
    result = dict(module=purpose, projection=str(preview), member=route["member"], evidence=[], delivery_ready=False)

    def step(stage, action, **extra):
        label = "excel" if purpose == "xlsx-edit" else "apkg"
        return dict(result, next=label + "_" + stage, action=action, **extra)

    plan_path = location / "visual-plan.json"
    if not plan_path.is_file():
        return step("plan", "核对本阶段的独立清单和来源；不可从成稿反推或沿用另一阶段的回执。")
    plan, plan_sha = visual.load(plan_path)
    cards = visual.entries(plan)
    visual.need(not plan.get("diagnostic_only") and len(cards) == count, "阶段清单范围不匹配")
    if not preview.is_file():
        return step("preview", "按媒体模板运行 web-media plan，准备本地投影和真实素材清单。")
    raw = preview.read_bytes()
    if b"[E##" in raw:
        warnings = []
        issues = txt_batch.check_formulas.inspect_card({"content": raw.decode("utf-8")}, 0, warnings)
        if issues or route.get(purpose + "_formula_sha256") != visual.digest(raw):
            return step("formulas", "按 G3.5 核对当前投影，记录通过后的哈希。", issues=issues)
    return txt_batch.inspect_visual(args, plan_path, plan, plan_sha, raw, args.review or location / "review.json",
                                    step, result, purpose=purpose, inputs=inputs, operation=route.get("operation", "new"))


def media(args, route, step):
    base = args.batch.resolve()
    location = folder(base, route, "media_dir", "media")
    run = folder(base, route, "run_dir", "run")
    filled = [p for p in (base / "filled.txt", run / "filled.txt") if p.is_file()]
    if not args.txt and len(set(filled)) > 1:
        return step("select_filled", "存在多个回填稿，使用 --txt 指定本批实际定稿，不猜最新一份。")
    final = args.txt or (filled[0] if filled else base / "filled.txt")
    if final.is_file():
        text = web_media.read_txt(final)
        visual.need(web_media.TAG.search(text) and not web_media.has_local_media(text)
                    and not web_media.SLOT.search(text), "回填稿缺少真实媒体标签或仍有占位")
        if route.get("target_name"):
            visual.need(lint_text(text)["deck_name"] == route["target_name"], "回填稿的目标牌组不符")
        exports = sorted(run.glob("export-*.txt"))
        if exports:
            refs = {}
            for path in exports:
                part = web_media.media_refs(web_media.read_txt(path))
                visual.need(not refs.keys() & part.keys(), "多个中转导出使用了重复编号")
                refs.update(part)
            template = web_media.read_txt(location / "template.txt")
            expected = web_media.finished_txt(web_media.fill_refs(template, refs), route["target_name"])
            visual.need(text == expected, "回填稿与本批模板、中转导出不一致，先核对原始证据，不重传")
        return final
    if args.txt:
        raise ValueError("指定的回填稿不存在，先找回原稿，不重新中转。")
    if run.exists() or route.get("relay_attempted") or (location / "upload-attempt.json").exists():
        return step("apkg_reconcile", "已有中转尝试或结果目录；只读核对牌库和已有导出，禁止重复上传。", blocked=True)
    if route.get("reuse_relay"):
        return step("apkg_fill", "核实同账号的中转导出，使用 --exported-txt --fill-only 离线回填，不重新上传。")
    if route["delivery"] == "txt-file":
        return step("apkg_local_only", "仅交文件不上传。缺有效引用时只交草稿和素材清单，不称为可导入成品。")
    return packages_for_preview(args, route, step, location, location / "template.txt")


def packages_for_preview(args, route, step, location, template):
    base = args.batch.resolve()
    preview = location / "preview.txt"
    if not template.is_file() or not visual.nonblank(route.get("target_name")):
        return step("apkg_template", "核对准确目标名 target_name 和带编号占位的媒体模板 media/template.txt。")
    packages = route.get("packages")
    if not packages:
        return step("apkg_packages", "按上传顺序登记已备好的 packages，缺包先备料，不删媒体。")
    visual.need(isinstance(packages, list) and all(map(visual.nonblank, packages)), "packages 需要路径数组")
    files = [web_media.check_apkg(base / p) for p in packages]
    visual.need(len({p.stem.casefold() for p in files}) == len(files) and all(p.stat().st_size for p in files),
                "中转包为空或同名")
    expected = web_media.apkg_projection(web_media.read_txt(template), route["target_name"])
    if preview.is_file():
        visual.need(preview.read_bytes() == expected.encode("utf-8"), "媒体预览与模板或目标不符")
    return projection(args, route, location, preview, "apkg", [template, *files], lint_text(expected)["card_count"])


def excel_media(args, route, step, original, export):
    base = args.batch.resolve()
    location = folder(base, route, "media_dir", "plan-dir")
    run = folder(base, route, "run_dir", "run")
    template = location / bulk_edit.RELAY_TEMPLATE
    if not (location / bulk_edit.IMAGE_PLAN).is_file():
        return step("excel_images", "用 plan-images 从原表冻结指定卡 ID、图片位置与旧标签。")
    plan, _ = visual.load(location / bulk_edit.IMAGE_PLAN)
    visual.need(plan["target"] == export["target"] and plan["original_sha256"] == export["original_sha256"],
                "换图计划与原表或账号目标不匹配")
    selected = bulk_edit.images.select(plan["request"], bulk_edit.read_book(original)[0])
    visual.need(template.read_bytes() == bulk_edit.images.relay_template(selected, plan), "换图模板已变化")
    exports = sorted(run.glob("export-*.txt"))
    if exports:
        bulk_edit.images.export_refs([p.read_bytes() for p in exports], bulk_edit.images.slots(selected))
        return step("excel_prepare_images", "核对中转导出来源，用 prepare-images 只生成原位修改的 Excel；不导入 filled.txt。")
    if route.get("relay_attempted") or run.exists() or route.get("reuse_relay"):
        return step("excel_reconcile", "先只读核对换图中转结果，保留原始导出；不重传。", blocked=True)
    if route["delivery"] == "txt-file":
        return step("apkg_local_only", "缺换图所需的真实引用，仅交文件不上传中转包。")
    return packages_for_preview(args, dict(route, target_name=plan["target"]["name"]), step, location, template)


def inspect(args, route):
    base = args.batch.resolve()
    edit = folder(base, route, "edit_dir", "." if (base / "batch.json").exists() else "edit-dir")
    source = folder(base, route, "export_dir", "." if (base / "export.json").exists() else "export-dir")
    operation = route.get("operation", "new")

    def step(stage, action, **extra):
        return dict(next=stage, action=action, **extra)

    if operation == "new":
        if route.get("txt_transport") != "apkg" and (
                (base / "filled.txt").exists() or (folder(base, route, "run_dir", "run") / "filled.txt").exists()
                or route.get("relay_attempted")):
            raise ValueError("存在中转痕迹，先核对路线，不切换成普通 TXT。")
        return txt_batch.inspect(args, route, relay=media)
    visual.need(operation == "edit" and not args.txt, "原位修改仅用本批 Excel 和 preview.txt，请核对 operation")
    member = route.get("member")
    if member not in ("free", "pro") or route.get("char_limit") != limits_for(member)["hard"]:
        return step("member", "核对会员与字数上限，不自动换路线。")
    if not (edit / "batch.json").is_file():
        if (edit / "modified.xlsx").exists():
            raise ValueError("已有改稿但缺少同批 batch.json，请找回原清单。")
        if not (source / "export.json").is_file():
            return step("excel_export", "核实目标账号与原卡范围，登记原始官网 Excel；不新建或重切章。")
        original, export = bulk_edit.past_export(source)
        if route.get("target_name"):
            visual.need(route["target_name"] == export["target"]["name"], "Excel 导出目标不匹配")
        if route.get("txt_transport") == "apkg":
            return excel_media(args, route, step, original, export)
        return step("excel_prepare", "按原卡 ID 冻结覆盖与保留项，按 G1–G3 审核原件后用 bulk-edit prepare。")
    batch = bulk_edit.check(edit)
    manifest, _ = visual.load(edit / "batch.json")
    visual.need(manifest["member"] == member, "本批 Excel 与会员记录不匹配")
    if (source / "export.json").exists():
        original, export = bulk_edit.past_export(source)
        visual.need(original == (edit / "original.xlsx").read_bytes() and export["target"] == batch.target,
                    "当前导出与待改批次不是同一基线或目标")
    if route.get("target_name"):
        visual.need(route["target_name"] == batch.target["name"], "Excel 目标不匹配")
    if not visual.nonblank(route.get("source_review")) or not visual.nonblank(route.get("design_ref")):
        return step("excel_scope", "核对实际原件、指定 ID 与保留项，记录 source_review 和 design_ref。")
    try:
        date.fromisoformat(route.get("docs", {}).get("tutuji", ""))
    except (ValueError, TypeError):
        return step("docs", "按 G2 核对本次实际查阅的语法日期，不补造。")
    return projection(args, route, edit, edit / "preview.txt", "xlsx-edit",
                      [edit / "batch.json", edit / "modified.xlsx"], len(batch.ids))
