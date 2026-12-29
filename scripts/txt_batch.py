"""Inspect a local MC4 TXT batch. Read-only; no signing, browser or write permission."""
import argparse
from datetime import date
from itertools import groupby
import json
from pathlib import Path
import sys

import check_chapter_plan
import check_formulas
import check_txt_visual as visual
import review_ledger as ledger
from delivery_route import missing_file_only_evidence
from txt.card_limits import limits_for
from txt.creator_handoff import require_txt_receipt, require_receipt, fingerprints, missing_visual
from txt.lint_txt import lint_text


def inspect(args, route=None, *, relay=None):
    base = args.batch.resolve()
    route_path = base / "delivery-route.json"
    chapters = base / "chapter_plan.json"
    plan_path = base / "visual-plan.json"
    review = args.review or base / "review.json"
    result = dict(batch=str(base), delivery_ready=False, write_authorization="not_checked",
                  evidence=[], chat_delivery="not_checked")

    def step(stage, action, **extra):
        return dict(result, next=stage, action=action, **extra)

    if route is None:
        if not route_path.is_file():
            return step("route", "按统一入口 mc4.py next 核对 S0 与 G0，未确认不默认交 TXT。")
        route, _ = visual.load(route_path)
    if route.get("delivery") == "openapi":
        return step("openapi", "回到 MC4 API 路线，批量正文用 mc4.py next。")
    if not visual.nonblank(route.get("sync")) or route["sync"] in ("needs_consent", "pending", "unset"):
        return step("sync", "核对 S0 的实际结果。待选择时停在 S0；异常按主流程说明并留痕。")
    if route.get("delivery") not in ("txt-file", "txt-manual", "txt-script") or missing_file_only_evidence(route):
        return step("route", "回到 mc4.py next 处理 G0；未获明确答复不默认只交文件，也不代选手动或脚本。")
    member = route.get("member")
    if member not in ("free", "pro") or route.get("char_limit") != limits_for(member)["hard"]:
        return step("member", "沿用 G0 会员状态，核对 member 和 char_limit。")
    result["evidence"].append("s0_g0_record")
    result["member"] = member
    if route.get("operation") == "edit":
        return step("excel", "按原 ID 走 references/txt/excel-bulk-edit.md 和 xlsx-edit 回执；不新建。")
    if route.get("operation", "new") != "new":
        return step("route", "核对是新建还是原位修改。")
    if not chapters.is_file():
        return step("chapter_plan", "先核对材料与切法，保存 chapter_plan.json，不先生成。")
    chapter_plan, _ = visual.load(chapters)
    issues = check_chapter_plan.validate(chapter_plan)
    if issues:
        return step("chapter_plan", "修正章节计划后再生成。", issues=issues)
    if route.get("style") not in ("sample", "deck-first", "custom", "designer", "toolbox", "single"):
        return step("style", "按 G1 核对样式；已明确不重问，单张免问。需要选择时，先发可打开的模版库 HTML 预览，再问样式。")
    if not visual.nonblank(route.get("source_review")):
        return step("source_review", "按 MC4 审材料，记录来源、适用的页序和图表盘点。")
    result["evidence"].append("g1_record_and_chapters")
    try:
        date.fromisoformat(route.get("docs", {}).get("tutuji", ""))
    except (TypeError, ValueError, AttributeError):
        return step("docs", "按 G2 实读适用语法后记日期；无有效文档只做草稿。")
    result["evidence"].append("g2_read_date_record")
    if not visual.nonblank(route.get("design_ref")):
        return step("design", "核对题型规范、模板或样卡，记录 G3 设计依据。")
    if not plan_path.is_file():
        return step("plan", "按来源独立建立 visual-plan.json；不得从成稿倒推。")
    plan, plan_sha = visual.load(plan_path)
    visual.verify_examples(plan, route)
    cards = visual.entries(plan)
    if route.get("plan_sha256") != plan_sha or plan.get("diagnostic_only"):
        return step("plan", "核对生成前 check-plan 留存的清单基线。不可用诊断稿或事后补签。")
    names = [(c if isinstance(c, str) else c["name"]).strip() for c in chapter_plan["chapters"]]
    if [k for k, _ in groupby(c["chapter"] for c in cards)] != names:
        return step("chapter_plan", "预期清单的章节或顺序与已确认方案不符。")
    if route["style"] == "single" and len(cards) != 1:
        return step("style", "多卡不适用单张样式豁免。按 G1 先发可打开的模版库 HTML 预览，再问样式。")
    result["evidence"].append("g3_design_record_and_plan")
    transport = route.get("txt_transport")
    if transport not in ("plain", "apkg"):
        return step("media", "按成卡实际媒体判断 plain 或 apkg；未盘清不能按无媒体处理。")
    txt = args.txt or base / ("filled.txt" if transport == "apkg" else "final.txt")
    if transport == "apkg" and relay:
        txt = relay(args, route, step)
        if isinstance(txt, dict):
            return txt
    if not txt.is_file():
        if transport == "apkg":
            return step("apkg", "按 web-media.md 核对中转阶段、预览及回填结果；不要重复上传。")
        return step("compose", "按容器参考封装 final.txt，保留已确认的顺序和内容。")
    raw = txt.read_bytes()
    text = raw.decode("utf-8")
    if relay:
        from web_media import SLOT, has_local_media
        if SLOT.search(text) or has_local_media(text):
            return step("fix_structure", "仍含待回填的媒体占位或本地预览引用，不能交付。")
    limits = limits_for(member)
    lint = lint_text(text, char_limit=limits["hard"], warn_limit=limits["soft"])
    if not lint["ok"]:
        return step("fix_structure", "修复结构或字数问题。", issues=lint["errors"])
    actual = [(c["name"], c["card_count"]) for c in lint["chapters"]]
    expected = [(k, len(list(g))) for k, g in groupby(c["chapter"] for c in cards)]
    if actual != expected:
        return step("fix_structure", "章节顺序或各章卡数不匹配。", actual=actual, expected=expected)
    result.update(warnings=lint["warnings"], cards=len(cards))
    result["evidence"].append("structure_passed")
    if "[E##" in text:
        warnings = []
        issues = check_formulas.inspect_card({"content": text}, 0, warnings)
        if issues or route.get("formula_checked_sha256") != visual.digest(raw):
            return step("formulas", "按 G3.5 复查最终正文，留存检查通过的 TXT 哈希。", issues=issues,
                        formula_warnings=warnings)
        result["evidence"].append("formula_check_record")
    result["projection"] = str(txt)
    return inspect_visual(args, plan_path, plan, plan_sha, raw, review, step, result)


def inspect_visual(args, plan_path, plan, plan_sha, raw, review, step, result,
                   *, purpose="txt-import", inputs=(), operation="new"):
    """Inspect the same G4 evidence for final TXT, APKG projection and Excel preview."""
    base = plan_path.parent
    def command(script, *parts, media=False):
        argv = [sys.executable, "-B", str(Path(__file__).resolve().with_name(script)), *map(str, parts)]
        if args.width:
            argv.extend(["--width", str(args.width)])
        if media and getattr(args, "media_manifest", None):
            argv.extend(["--media-manifest", str(args.media_manifest.resolve())])
        return argv

    projection = result["projection"]
    if visual.digest(Path(projection).read_bytes()) != visual.digest(raw):
        raise ValueError("取证稿在检查中发生变化。")
    report = args.report
    if not report:
        choices = list((base / "shots").glob("preview-*/report.json"))
        if len(choices) > 1:
            return step("select_report", "有多个报告，用 --report 指向本轮报告，不猜最新一份。")
        if not choices:
            argv = command("check_txt_visual.py", "capture", projection, "--plan", plan_path,
                           "--member", result["member"], "--output", base / "shots", media=True)
            if getattr(args, "offline", False):
                argv.append("--offline")
            return step("capture", "按 txt-visual-gate.md 对本批定稿取证；含图先备妥 --media-manifest。", argv=argv)
        report = choices[0]
    queue, report_sha, _, paste_sha = visual.evidence_queue(report, raw, plan, args.width)
    root, binding = ledger.context(plan_path, plan, raw, report, queue)
    binding.update(txt_sha256=visual.digest(raw), plan_sha256=plan_sha, report_sha256=report_sha,
                   web_paste_sha256=paste_sha)
    result.update(report=str(report), review_binding=binding)
    pending = ledger.pending(root, queue)
    if not review.is_file():
        return step("visual_review" if pending else "verify", "按队列逐卡实看，每批最多 10 张，随即保存阶段回执并 verify；有效观察可复用。",
                    queue=pending)
    try:
        ledger.review(root, binding, queue, review, report, write=False)
    except ledger.IncompleteReview as error:
        if len(error.missing) == len(pending):
            return step("visual_review", "继续实看待审卡，每批最多 10 张并立即 verify。", queue=pending)
        # Valid unarchived observations must be saved before taking the next chunk.
    except (ValueError, KeyError, TypeError, OSError) as error:
        return step("visual_review", "核对逐卡观察、反馈和当前截图绑定，修正后 verify。", reason=str(error), queue=pending)
    if pending:
        return step("verify", "逐卡记录待 verify 归档；不能代签。",
                    argv=command("check_txt_visual.py", "verify", projection, "--plan", plan_path,
                                 "--report", report, "--review", review))
    receipt = report.parent / (purpose + "-handoff.json")
    try:
        row, _ = visual.load(receipt)
        seal = json.loads(ledger.blob(root / "receipts", row["proof_sha256"]))
        visual.need(all(seal.get(k) == v for k, v in binding.items())
                    and seal["review_sha256"] == visual.digest(review.read_bytes())
                    and all(seal["records"][r["key"]]["observation"] == ledger.latest(root, r)
                            for r in queue), "当前逐卡证据与交接回执不一致")
        if purpose == "txt-import":
            url, _ = require_txt_receipt(receipt, txt_sha=binding["txt_sha256"], count=len(queue))
        else:
            ref = row.get("visual_receipt") or {}
            visual.need(ref.get("sha256") == row["proof_sha256"] and Path(ref["root"]).resolve() == root.resolve()
                        and not missing_visual(receipt, len(queue), stamp=row), "缺少本批视觉回执或逐卡证据")
            url = require_receipt(receipt, purpose=purpose, txt_sha=binding["txt_sha256"], count=len(queue),
                                  bindings={"files": fingerprints(inputs)})
    except (ValueError, KeyError, TypeError, OSError) as error:
        argv = command("deliver.py", "txt", projection, "--plan", plan_path, "--report", report,
                       "--review", review, "--purpose", purpose, media=True)
        for item in inputs:
            argv.extend(["--bind-input", str(item)])
        return step("handoff", f"用 deliver.py txt --purpose {purpose} 复验并启动本批检查平台。",
                    reason=str(error), bind_inputs=[str(p) for p in inputs], argv=argv)
    result["evidence"].append("g4_live_receipt")
    if purpose != "txt-import":
        if purpose == "apkg":
            if operation == "edit":
                action = "交接中转预览链接，按 Excel 原位换图规则核对本批中转授权；不提交最终稿。"
            else:
                action = ("先交中转预览链接。按 TXT CLI 契约核对本批委托；已委托脚本导入或中转时，"
                          "核对账号后直接取引用并回填，不另请批准。未委托脚本则不代传；本阶段不提交最终稿。")
        else:
            action = "交接同稿链接和 Excel 改动范围；交接不等于上传许可。"
        return step("handoff_ready", action, preview_url=url, receipt=str(receipt))
    return step("deliver", ("用内置 deliver 生成交接内容，先发链接。普通新增已有本批脚本导入委托则继续，"
                            "不另请批准；手动、仅预览或仅交文件不代提交，不自动重传。"),
                preview_url=url, receipt=str(receipt), delivery_ready=True,
                argv=[sys.executable, "-B", str(Path(__file__).resolve().parent / "txt/cli.py"),
                      "deliver", projection, "--member", result["member"], "--receipt", str(receipt)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["next"])
    parser.add_argument("--batch", type=Path, required=True)
    for name in ("txt", "report", "review"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--width", type=visual.card_width_arg)
    try:
        result = inspect(parser.parse_args())
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        result = dict(next="check_evidence", reason=str(error), delivery_ready=False,
                      write_authorization="not_checked")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result["next"] == "check_evidence" else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
