"""MC4 next: read-only by default; --startup checks S0 without authorizing card writes."""
import argparse
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile

import api_batch
import check_txt_visual as visual
from delivery_route import missing_file_only_evidence, route_question


def step(stage, action, *, blocked=False, **extra):
    return dict(status="blocked" if blocked else "pending", stage=stage,
                missing=[stage], next={"action": action}, **extra)


def normalize(row):
    data = dict(row)
    stage, action = data.pop("next"), data.pop("action")
    argv = data.pop("argv", None)
    result = step(stage, action, **data)
    if argv:
        result["next"]["argv"] = argv
    return result


def pending_route(route):
    member = route.get("member")
    reason = "仅交文件没有用户明确答复的记录；核对同批原话，不能把已有 TXT 当确认。" if missing_file_only_evidence(route) else ""
    action = ("按 G0 核对本批已有明确答复；会员未知时，先确认会员。" if member not in ("pro", "free") else
              "按 G0 核对本批已有明确答复；未选导入方式时只发这道问题，不重问会员。")
    result = step("route", reason + action + "逐字展示 next.question 并等回复，不先问样式、牌组或分章，不默认交 TXT。")
    result["next"]["question"] = route_question(member)
    return result


def next_step(args, startup=None):
    base = args.batch.resolve()
    record = base / "delivery-route.json"
    route, route_sha = visual.load(record) if record.exists() else ({}, None)
    if startup is not None:
        route["sync"] = startup["status"]
    delivery = route.get("delivery")
    api = any((base / name).exists() for name in ("journal.json", "journal.json.g4",
                                                 "frozen.json", "created-receipts.json"))
    edit = base / route.get("edit_dir", "edit-dir")
    source = base / route.get("export_dir", "export-dir")
    run = base / route.get("run_dir", "run")
    if not all(p.resolve().is_relative_to(base) for p in (edit, source, run)):
        raise ValueError("批次目录必须位于同一批次根下")
    attempted = {p / "upload-attempt.json" for p in (base, base / "edit-dir", edit)
                 if (p / "upload-attempt.json").exists()}
    excel = any((p / f).exists() for p in (base, edit, base / "edit-dir") for f in ("batch.json", "modified.xlsx"))
    excel |= any((p / "export.json").exists() for p in (base, source, base / "export-dir"))
    web = excel or bool(attempted) or any(p.exists() for p in
                                    (base / "final.txt", base / "filled.txt", run / "filled.txt"))
    if (api and web) or (api and route_sha and delivery != "openapi") or (web and delivery == "openapi"):
        return step("route_conflict", "路线和现有批次证据冲突。先只读核对原目录、台账和已写范围，禁止重发。", blocked=True)
    if attempted or (delivery != "openapi" and route.get("submission", "none") != "none"):
        from txt.submission import inspect_attempt
        state = "uncertain"
        if (len(attempted) == 1 and delivery == "txt-script" and
                route.get("operation", "new") == ("edit" if excel else "new")):
            state = inspect_attempt(next(iter(attempted)), route.get("target_name"), excel)
        if state == "verified" and route.get("submission", "none") in ("none", "verified", "submitted", "attempted"):
            return dict(status="batch_complete", stage="readback_verified", submission=state, missing=[],
                        delivery_ready=False, next={"action": "独立回读一致，禁止重传；核对客户端预览和交接。"})
        return step("readback_only", "已有提交痕迹或结果不明。只读独立导出核对整批、身份、顺序和正文；禁止重传。", blocked=True, submission=state)
    if not route_sha and not api:
        if startup is not None:
            return pending_route(route)
        return step("route", "正式开工用 next --startup 自动核对 S0，再按 G0 保存 delivery-route.json；不猜路线或授权。")
    sync_pending = bool(route_sha) and route.get("sync") not in ("done", "off", "busy", "error", "partial")
    if sync_pending and not api:
        return step("sync", "先核对 S0 实际结果；needs_consent 待用户选择，异常按系列同步说明处理。")
    if not api and (delivery not in ("openapi", "txt-file", "txt-manual", "txt-script")
                    or missing_file_only_evidence(route)):
        return pending_route(route)
    if not api and route.get("operation", "new") == "new":
        from word_examples import inventory
        try:
            inventory(route)
        except ValueError as error:
            return step("example_choice", str(error))
    if delivery == "openapi" or api:
        if args.report or args.txt or args.review:
            raise ValueError("API 使用 --prewrite-report 等分阶段参数，不能混用 TXT 报告。")
        if not (base / "journal.json").is_file() and any((base / x).exists() for x in
                                                        ("created-receipts.json", "journal.json.g4")):
            return step("missing_journal", "已有写入或绑定痕迹；找回原台账，只读核对，不重建、不重发。", blocked=True)
        if not api:
            import check_chapter_plan
            from datetime import date
            if route.get("operation", "new") not in ("new", "edit", "copy"):
                return step("route", "核对是否为新建、改正文或原样复制。")
            if route.get("operation") == "copy":
                return step("copy_scope", "按 pure-copy.md 冻结原卡与范围，建立原样复制 journal，不制作新稿。")
            if not visual.nonblank(route.get("source_review")):
                return step("source_review", "按 G1 核对来源、材料结构、页序及图表，不先写入。")
            if route.get("operation", "new") == "new":
                path = base / "chapter_plan.json"
                if not path.is_file() or check_chapter_plan.validate(visual.load(path)[0]):
                    return step("chapter_plan", "核对切法和 chapter_plan.json，未确认不能批量生成。")
                if route.get("style") not in ("sample", "deck-first", "designer", "toolbox", "custom", "single"):
                    return step("style", "按 G1 核对样式；已明确不重问，单张免问。需要选择时，先发可打开的模版库 HTML 预览，再问样式。")
            try:
                for key in ("openapi", "tutuji"):
                    date.fromisoformat(route.get("docs", {}).get(key, ""))
            except (ValueError, TypeError):
                return step("docs", "按 G2 核对本次实际读取的 OpenAPI 与语法文档日期。")
            if not visual.nonblank(route.get("design_ref")):
                return step("design", "按 G3 核对题型规范、模板或原卡依据。")
        args.width = args.width or 375
        result = api_batch.evaluate(args)
        if sync_pending:
            if result["status"] != "blocked" and result["stage"] not in ("reconcile_get", "review_differences"):
                return step("sync", "保留原台账并核对 S0，不重建批次或重发。", resume_stage=result["stage"])
            result["sync_pending"] = True
        result.update(route="openapi", legacy_route=not route_sha)
    else:
        if ((excel and route.get("operation", "new") != "edit")
                or (route.get("operation") == "edit" and (base / "final.txt").exists())):
            return step("route_conflict", "新建稿与 Excel 原位修改的范围冲突。核对原批次和卡 ID，不切换路线。", blocked=True)
        if (args.pilot_report or args.prewrite_report or args.preview_report or args.visual_report
                or args.visual_txt or args.pilot_review_mode == "client"):
            raise ValueError("TXT 使用 --report、--review；收到 API 专属参数，请核对路线。")
        # Reuse the standalone CLI modules without loading browser dependencies.
        txt_dir = str(Path(__file__).resolve().parent / "txt")
        if txt_dir not in sys.path:
            sys.path.insert(1, txt_dir)
        import web_batch
        result = normalize(web_batch.inspect(args, route))
        result.update(route=delivery, operation=route.get("operation", "new"))
    if (visual.digest(record.read_bytes()) if record.exists() else None) != route_sha:
        raise ValueError("检查中批次路线发生变化，请重新运行。")
    return result


def advance(args, out):
    if not args.startup:
        return next_step(args)
    import check_updates
    out["read_only"] = False
    cache = os.getenv("MARKJI_PREVIEW_CACHE")
    if cache or os.getenv("LOCALAPPDATA"):
        folder = Path(cache) if cache else Path(os.environ["LOCALAPPDATA"]) / "MemoCardest" / "markji-preview"
        try:
            warning = json.loads((folder / "refresh-error.json").read_text("utf-8-sig"))["message"]
            out["preview_notice"] = "向用户说明上次官网组件更新失败：" + warning + " 本批以重新自检结果为准。"
        except (OSError, ValueError, TypeError, KeyError):
            pass
    report = check_updates.startup(args.task_dir or args.batch, refresh=args.refresh)
    out["s0"] = report
    if report["status"] == "needs_consent":
        return step("sync", "请先选择：仅这次同步 / 以后每次开工时自动同步 / 不需要（长期关闭）。保存选择后重跑开工命令，不安装后台任务。")
    actual = report.get("sync_report", report)
    if any(item.get("id") == "memo-cardest" for item in actual.get("updated", [])):
        return step("restart", "墨卡大师已更新，先重启或新开会话再继续。", blocked=True)
    if report["status"] not in ("done", "off", "busy", "partial", "error"):
        return step("sync", "无法确定 S0 结果，先核查授权和状态。", blocked=True)
    if report["status"] in ("busy", "partial", "error"):
        out["sync_notice"] = "说明未同步或部分失败；仅继续不依赖同步的业务，不重置授权。"
    return next_step(args, report)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check-sync", help="核验三端技能、版本、文件与旧 TXT 路由")
    check.add_argument("--root", type=Path, action="append", help="依次指定三个技能根，首个为基线")
    nxt = sub.add_parser("next", aliases=["status"], help="默认只读；正式开工或恢复时加 --startup")
    api_batch.add_options(nxt, width=None)
    nxt.add_argument("--startup", action="store_true", help="正式开工或恢复：按全系偏好自动执行 S0")
    nxt.add_argument("--task-dir", type=Path, help="多批共用的本次任务目录，默认用批次目录")
    nxt.add_argument("--refresh", action="store_true", help="用户明确要求检查更新时绕过缓存，仍需同步授权")
    for field in ("txt", "report", "review"):
        nxt.add_argument("--" + field, type=Path)
    args = parser.parse_args(argv)
    if args.command == "check-sync":
        import check_sync
        return check_sync.main(args.root)
    if args.startup and (args.offline or args.command == "status"):
        parser.error("--startup 仅用于正式 next，不能和 status 或 --offline 一起使用")
    if not args.startup and (args.task_dir or args.refresh):
        parser.error("--task-dir 和 --refresh 只适用于 next --startup")
    out = dict(schema=1, read_only=True, batch=str(args.batch.resolve()), delivery_ready=False,
               chat_delivery="not_checked", write_authorization="not_checked", eligible_planned_keys=[])
    try:
        out.update(advance(args, out))
        if args.startup:
            out["read_only"] = False
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, BadZipFile) as error:
        out.update(step("check_evidence", "核对同批证据、路径与实际状态，不补签、不重发。",
                        blocked=True, reason=str(error)))
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 2 if out["status"] == "blocked" else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
