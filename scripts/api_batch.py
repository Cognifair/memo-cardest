"""Read-only next-step router for one guarded Memo-Cardest API body batch."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import zipfile

sys.dont_write_bytecode = True
import api_batch_gate as gate
import change_journal as journal
import check_api_visual as api_visual
import check_txt_visual as txt_visual
import write_guard


def command(script, *args):
    return [sys.executable, "-B", str(Path(__file__).with_name(script).resolve()), *map(str, args)]


def report_path(explicit, directory, pattern, flag):
    if explicit:
        return explicit.resolve()
    reports = list(directory.glob(pattern))
    gate.need(len(reports) <= 1, f"multiple_capture_reports_select_{flag}")
    return reports[0].resolve() if reports else None


def inspect(args, out):
    batch = args.batch.resolve()
    plan_path, frozen, ledger = (batch / name for name in ("visual-plan.json", "frozen.json", "journal.json"))
    root = gate.gate_dir(ledger)
    pilot_txt, pilot_plan = root / "pilot.txt", root / "pilot-plan.json"
    native = batch / "native-pilot-review.json"
    pilot_review = batch / "pilot-review.json"
    preview_review = batch / "preview-pilot-review.json"
    full_review = batch / "full-review.json"
    snapshots = gate.snapshots_path(ledger)
    out.update(batch=str(batch), scope="batch", write_authorization="not_checked", eligible_planned_keys=[])

    def step(stage, missing, action, argv=None, *, blocked=False):
        out.update(status="blocked" if blocked else "batch_complete" if stage == "delivered" else "pending",
                   stage=stage, missing=missing,
                   next=dict(action=action, **({"argv": argv} if argv else {})))

    if ledger.is_file():
        raw = gate.read(ledger)
        if any(i.get("operation") == "copy" for i in raw["items"]):
            import copy_batch
            gate.need(args.pilot_review_mode != "client", "copy_requires_separate_requested_client_review")
            return copy_batch.route(ledger, journal.validate_journal(raw), out, step)
        if (batch / "created-receipts.json").is_file():
            external = gate.untracked_creates(ledger, journal.validate_journal(raw))
            if external:
                out.update(read_only_keys=external, external_creates=len(external))
                return step("reconcile_external_creates", ["independent_get", "journal_reconciliation"],
                            "创建回执与待写台账冲突。先核对已有 ID 和独立 GET；不重发、不重跑写前截图，"
                            "不把创建回执当成验收。", blocked=True)

    gate_args = ("--journal", ledger)
    plan_args = ("--plan", plan_path)
    api_args = (*plan_args, *gate_args, "--snapshots", snapshots, "--width", args.width)
    capture_options = []
    if args.offline:
        capture_options.append("--offline")
    if args.media_manifest:
        capture_options.extend(("--media-manifest", args.media_manifest.resolve()))

    if not plan_path.is_file() or not frozen.is_file():
        if ledger.is_file():
            old = journal.validate_journal(gate.read(ledger))
            if any(item["status"] != "planned" for item in old["items"]):
                return step("legacy_batch", ["original_frozen_plan"],
                            "已写入却缺原计划或冻结证据；只读盘点或历史补验，不补造、不重发。", blocked=True)
    if not plan_path.is_file():
        return step("plan", ["original_sources", "visual-plan.json"],
                    "先确认章节与原始来源、图表处理选择，再保存独立题答清单；不能从成稿倒推。")
    plan, _ = txt_visual.load(plan_path)
    _, keys = api_visual.plan_cards(plan)
    out["total_cards"] = len(keys)
    if not frozen.is_file():
        gate.source_inventory(plan)
        return step("freeze", ["frozen.json"], "冻结原始来源及独立题答清单。",
                    command("api_batch_gate.py", "freeze", *plan_args, "--out", frozen))
    plan, _, keys, basis, _ = gate.frozen_plan(plan_path, frozen)
    if not ledger.is_file():
        return step("journal", ["journal.json"], "按原始计划建立整批 journal；正文、目标和 Word 来源需对账，不发写请求。")
    state = journal.validate_journal(gate.read(ledger))
    items = {i["key"]: i for i in gate.body_items(state)}
    gate.need(list(items) == keys and len(items) == len(state["items"]), "journal_body_scope_mismatch")
    decks = {i["expected"]["deck_id"] for i in items.values()}
    gate.need(len(decks) == 1, "g4_requires_one_target_deck_per_batch")
    _, stop = write_guard.paths(next(iter(decks)))
    stopped = stop.exists()
    counts = Counter(i["status"] for i in items.values())
    out.update(counts=dict(counts), stop_requested=stopped)

    if not (root / "binding.json").is_file():
        if counts["planned"] != len(items):
            return step("legacy_batch", ["g4_write_binding_required"],
                        "已有写入历史但无写前绑定：仅独立 GET／历史补验，不补造绑定，不重发。", blocked=True)
        gate.need(not root.exists(), "incomplete_g4_directory_preserve_evidence")
        if gate.requires_content_review(state):
            out["checking"] = "content_review"
            gate.need("content_coverage" in plan, "content_gate_source_inventory_required")
            if not gate.content_review_path(ledger).is_file():
                return step("content_review", ["content-review.json"],
                            "回到原件复扫并逐项核对定稿，保存内容验收回执；禁止试写。",
                            command("api_batch_gate.py", "content-evidence", *gate_args, *plan_args,
                                    "--frozen", frozen), blocked=True)
        out["checking"] = "stage"
        gate.stage_inputs(state, plan_path, frozen, gate.content_review_path(ledger))
        return step("stage", ["binding.json"], "对账整批计划并生成本地试卡。",
                    command("api_batch_gate.py", "stage", *gate_args, *plan_args, "--frozen", frozen))

    out["checking"] = "binding"
    _, binding = gate.paths(ledger, state, keys[0])
    if any(item["status"] == "planned" for item in items.values()):
        gate.check_content_binding(ledger, state, binding)
    gate.need(binding["full_plan_sha256"] == basis["plan_sha256"], "g4_bound_plan_changed")
    pilots = binding["pilot_keys"]
    gate.need(isinstance(pilots, list) and pilots and len(set(pilots)) == len(pilots)
              and set(pilots) <= set(keys), "invalid_g4_pilot_keys")
    gate.need(gate.file_sha(pilot_txt) == binding["pilot_txt_sha256"]
              and gate.file_sha(pilot_plan) == binding["pilot_plan_sha256"], "g4_pilot_input_changed")
    out["pilot_keys"] = pilots
    local_exists = (root / "local.json").is_file()
    postwrite_exists = any((root / name).is_file() for name in ("client.json", "preview.json"))
    v2 = "review_policy_sha256" in binding
    out["review_mode"] = "prewrite_and_readback" if v2 else "legacy"
    if not local_exists and not v2:
        gate.need(counts["planned"] == len(items) and not postwrite_exists, "local_pilot_evidence_missing_after_write")
        out["checking"] = "local_pilot"
        report = report_path(args.pilot_report, batch / "pilot-shots", "preview-*/report.json", "pilot_report")
        if not report:
            return step("pilot_capture", ["pilot_report"], "截图后保留 capture 返回的 report 路径。",
                        command("check_txt_visual.py", "capture", pilot_txt, "--plan", pilot_plan,
                                "--member", "pro", "--output", batch / "pilot-shots", "--width",
                                args.width, *capture_options))
        out["review_report"] = str(report)
        txt = pilot_txt.read_bytes()
        queue, report_sha, _, paste_sha = txt_visual.evidence_queue(report, txt, gate.read(pilot_plan), args.width)
        if not pilot_review.is_file():
            return step("pilot_review", ["pilot-review.json"],
                        "对照原材料看完试卡的所有分段和图片，保存实看回执。")
        txt_visual.verify_review(pilot_review, queue, gate.sha(txt), gate.file_sha(pilot_plan), report_sha, paste_sha)
        return step("record_local", ["local.json"], "登记已完成的本地看图回执（不代表写入授权）。",
                    command("api_batch_gate.py", "approve-local", *gate_args, "--report", report, "--review", pilot_review))

    out["checking"] = "write_evidence"
    gate.authorize(ledger, state, pilots[0], writing=False)
    mode = gate.expansion_mode(ledger, state, binding)
    requested = getattr(args, "pilot_review_mode", "preview")
    released = bool(mode and (requested != "client" or mode == "client"))
    out.update(expansion_review=mode, client_preview="pilot_checked" if mode == "client" else "not_checked")
    if not mode:
        gate.need(all(x["status"] == "planned" for k, x in items.items() if k not in pilots),
                  "outside_pilot_write_without_current_postwrite_receipt")
    authorized_scope = keys if released else pilots
    for key in authorized_scope:
        gate.check_bound_material(items[key], binding)

    verified = [k for k in keys if items[k]["status"] == "verified"]
    mapped = []
    if snapshots.is_file():
        data = gate.read(snapshots)
        gate.need(data.get("schema") == 1 and set(data) == {"schema", "cards"}
                  and isinstance(data["cards"], dict) and set(data["cards"]) <= set(keys), "invalid_get_snapshot_scope")
        if set(verified) & set(data["cards"]):
            out["checking"] = "get_snapshots"
            _, _, mapped = api_visual.prepare(plan, [ledger], snapshots, subset=True)
    captured_keys = {row["key"] for row in mapped}
    out["independent_get_cards"] = len(captured_keys)
    if not v2 and 0 < len(captured_keys) < len(keys):
        out["optional_subset"] = dict(keys=[row["key"] for row in mapped], guarded_delivery=False,
            argv=command("check_api_visual.py", "capture", *api_args, "--verified-subset",
                         "--output", batch / "subset-shots", *capture_options))

    unresolved = [k for k, item in items.items() if item["status"] in ("uncertain", "written", "mismatch")
                  or (item["status"] == "verified" and k not in captured_keys)]
    def compare(pilot):
        return command("check_api_visual.py", "reconcile", *gate_args, "--output", batch / "exceptions",
                       "--width", args.width, *(["--pilot"] if pilot else []), *capture_options)

    if unresolved:
        if v2 and all(items[k]["status"] == "mismatch" for k in unresolved):
            return step("review_differences", ["current_independent_get"],
                        "核查独立回读差异；仅能定位的异常卡取证，未解决不得放行。", compare(not released))
        out["read_only_keys"] = unresolved
        out["unbound_unknown_keys"] = [k for k in unresolved if items[k]["bound_card_id"] is None]
        return step("reconcile_get", ["current_independent_get"],
                    "暂停新增写入；按稳定键和已知身份只读核对。无 ID 的未知创建先人工查对，不能猜 ID 或重发。")
    held = [k for k, item in items.items() if item["status"] in ("failed", "skipped")]
    if held:
        out["held_keys"] = held
        return step("resolve_rejection_or_scope", ["operator_resolution"],
                    "确认拒绝原因或范围缺口并由操作者决定；不自动重试、删项或缩小验收范围。", blocked=True)

    planned = [k for k in authorized_scope if items[k]["status"] == "planned"]
    if planned:
        if stopped:
            return step("write_stopped", ["operator_stop_resolution"],
                        "保持停止；先确认没有在途请求并核对远端，再由操作者决定是否恢复。")
        out["checking"] = "prewrite_evidence"
        if not binding.get("prewrite"):
            return step("legacy_prewrite", ["g4_prewrite_binding_required"],
                        "原批次缺全批写前绑定。保留 journal 与已写证据；仅核对已写项。未写项须重新对账、建批并验收，不重发。", blocked=True)
        inputs = gate.prewrite_inputs(ledger, state, binding)
        handoff = gate.current_prewrite(ledger, inputs)
        if not handoff:
            txt, prewrite_plan, _, _ = inputs
            shots, review = batch / "prewrite-shots", batch / "prewrite-review.json"
            capture = command("check_txt_visual.py", "capture", txt, "--plan", prewrite_plan,
                              "--output", shots, "--member", "pro", "--width", args.width, *capture_options)
            explicit = getattr(args, "prewrite_report", None)
            report = report_path(explicit, shots, "preview-*/report.json", "prewrite_report")
            if not report:
                return step("prewrite_capture", ["prewrite_report"],
                            "核对整稿，先复用同任务预览的有效截图，仅补缺失或变化的卡。尚不可写入试卡。", capture)
            raw = txt.read_bytes()
            projection = gate.read(prewrite_plan)
            if v2 and gate.read(report).get("screenshots", {}).get("allCardsCaptured") is False:
                rows, _, _, _ = txt_visual.evidence_queue(report, raw, projection, args.width,
                                                          recover_incomplete=True)
                missing = [n for n, row in enumerate(rows, 1) if row is None]
                gate.need(missing, "incomplete_report_missing_card_numbers")
                out.update(incomplete_report=str(report), missing_cards=missing)
                return step("prewrite_resume", ["complete_prewrite_report"],
                            f"同稿缺 {len(missing)} 张截图，恢复完整卡并补图。新报告用 --prewrite-report 指定，不得写入。",
                            [*capture, "--resume-report", str(report)])
            queue, report_sha, _, paste_sha = txt_visual.evidence_queue(report, raw, projection, args.width)
            review_basis = dict(txt_sha256=gate.sha(raw), plan_sha256=gate.file_sha(prewrite_plan),
                                report_sha256=report_sha, web_paste_sha256=paste_sha)
            if v2:
                import review_ledger as ledger_reviews
                from capture_reuse import api_observations
                store, fields = ledger_reviews.context(prewrite_plan, projection, raw, report, queue)
                review_basis.update(fields)
                reused = api_observations(prewrite_plan, projection, raw, gate.read(report), queue)
                todo = ledger_reviews.pending(store, queue, reused)
                out.update(review_report=str(report), reviews_dir=str(store), review_queue=todo,
                           reused=len(queue) - len(todo), review_binding=review_basis)
            else:
                out.update(review_report=str(report), review_queue=queue, review_binding=review_basis)
            if not review.is_file():
                if v2 and not todo:
                    return step("prewrite_review", ["prewrite-review.json"],
                                "本批无待审卡。用当前 review_binding 和空 cards、空 feedback、"
                                "self_errors_found: false 保存 prewrite-review.json 后继续；不重新看图。")
                return step("prewrite_review", ["prewrite-review.json"],
                            "按 review_queue 对照来源，实看待审卡的全部分段，v2 每批最多 10 张即 verify 归档。不要重截整批或等待用户代验。")
            if v2:
                try:
                    ledger_reviews.review(store, review_basis, queue, review, report, write=False, reused=reused)
                except ledger_reviews.IncompleteReview:
                    return step("prewrite_review", ["prewrite-review.json"],
                                "按 review_queue 继续实看，每批最多 10 张，立即 verify 归档。")
            else:
                txt_visual.verify_review(review, queue, review_basis["txt_sha256"], review_basis["plan_sha256"],
                                         report_sha, paste_sha)
            media_args = ("--media-manifest", args.media_manifest.resolve()) if args.media_manifest else ()
            return step("prewrite_handoff", ["current_creator_preview"],
                        "启动全批待写检查平台，先发链接。核对本批原任务的写入范围；已明确委托普通新增不另问批准，未交接不试写。",
                        command("deliver.py", "api-prewrite", *gate_args, "--report", report, "--review", review,
                                "--width", args.width, *media_args))
        out["prewrite_preview_url"] = handoff["preview_url"]
        out["required_message"] = f"[打开检查平台]({handoff['preview_url']})"
        out["eligible_planned_keys"] = planned
        return step("expand" if released else "pilot_write", ["check_task_write_scope"],
                    "核对当前稿链接和本批原任务；漏发先补发，勿等用户验收。普通新增已明确委托时不再问批准，仅对已授权的 planned 键用 UploadTask 写入并独立 GET。")
    if not released and requested == "client":
        out["checking"] = "client_pilot"
        if not native.is_file():
            return step("client_review", ["native-pilot-review.json"],
                        "在真实登录客户端验证牌组列表及绑定试卡，保存截图回执；本地截图或 GET 不能替代。")
        gate.check_client_receipt(ledger, native)
        return step("record_client", ["client.json"], "登记真实客户端试卡回执。",
                    command("api_batch_gate.py", "approve-client", *gate_args, "--receipt", native))
    if not released and v2:
        return step("pilot_readback", ["pilot_readback_receipt"],
                    "独立回读核对试卡；一致且写前证据充分即可扩量。", compare(True))
    if not released:
        out["checking"] = "preview_pilot"
        report = report_path(getattr(args, "preview_report", None), batch / "preview-pilot-shots",
                             "api-visual-*/preview-*/report.json", "preview_report")
        if not report:
            return step("preview_capture", ["preview_pilot_report"], "对实际写入后独立 GET 的试卡取证；无需打开墨墨。",
                        command("check_api_visual.py", "capture", *api_args, "--expansion-pilot",
                                "--output", batch / "preview-pilot-shots", *capture_options))
        out["review_report"] = str(report)
        evidence_txt = report.parent.parent / "readback-evidence.txt"
        queue, hashes, scope_sha, paste_sha, preview_basis, mapping = gate.preview_queue(
            ledger, plan_path, evidence_txt, report, args.width)
        out["review_binding"] = dict(**hashes, **preview_basis, plan_sha256=scope_sha, web_paste_sha256=paste_sha)
        out["review_queue"] = [dict(row, **{k: v for k, v in mapping[row["card"] - 1].items() if k != "card"})
                               for row in queue]
        if not preview_review.is_file():
            return step("preview_review", ["preview-pilot-review.json"],
                        "逐张打开试卡的所有截图、对照原料；保存实看回执，不请用户代截图。")
        proof = gate.read(preview_review)
        gate.need(all(proof.get(k) == v for k, v in preview_basis.items()),
                  "pilot_review_not_bound_to_current_get")
        txt_visual.verify_review(preview_review, queue, hashes["txt_sha256"], scope_sha,
                                 hashes["report_sha256"], paste_sha)
        return step("record_preview", ["preview.json"], "登记检查平台回执；真实客户端未验。",
                    command("api_batch_gate.py", "approve-preview", *gate_args, *plan_args,
                            "--txt", evidence_txt, "--report", report, "--review", preview_review,
                            "--width", args.width))

    out["checking"] = "full_delivery"
    delivery_path = root / "delivery.json"
    if gate.delivery_current(ledger):
        record = gate.read(delivery_path)
        if record["journals"] != [str(ledger)] or record["snapshots"] != str(snapshots):
            return step("external_delivery_scope", ["matching_journal_chain"],
                        "已有其他快照／修复链的回执；请走原 G4 多 journal 流程核对，不能按单批入口认领。", blocked=True)
        if "evidence_txt" in record:
            from deliver import current
            out["delivery"] = str(delivery_path)
            gate.need(gate.file_sha(record["evidence_txt"]) == record["txt_sha256"],
                      "api_visual_evidence_txt_changed")
            row = current(root / "handoff.json", record["txt_sha256"], gate.file_sha(delivery_path))
            if row:
                out["preview_url"] = row["preview_url"]
                return step("preview_ready", ["task_preview_in_reply"],
                            "本批平台就绪；运行 deliver.py task，把总入口放进交付回复，不能只交文件。")
            media_args = ("--media-manifest", args.media_manifest.resolve()) if args.media_manifest else ()
            return step("handoff", ["reachable_creator_preview"],
                        "全量验收已通过；执行交付，把 final_message 放进回复。",
                        command("deliver.py", "api", *gate_args, *media_args))
    if v2:
        return step("full_readback", ["readback_receipt"],
                    "核对全批独立回读，只对差异或证据不足的卡片取证。", compare(False))
    report = report_path(args.visual_report, batch / "full-shots", "api-visual-*/preview-*/report.json", "visual_report")
    if not report:
        return step("full_capture", ["full_visual_report"], "对当前全批独立 GET 快照截图；旧图不能代替。",
                    command("check_api_visual.py", "capture", *api_args, "--output",
                            batch / "full-shots", *capture_options))
    out["review_report"] = str(report)
    evidence_txt = (args.visual_txt or report.parent.parent / "readback-evidence.txt").resolve()
    rendered, binding_hashes, _ = api_visual.prepare(plan, [ledger], snapshots)
    gate.need(evidence_txt.read_bytes() == rendered, "api_visual_evidence_txt_changed")
    capture_basis = gate.read(evidence_txt.parent / "api-capture-basis.json")
    expected_basis = dict(schema=1, scope="full", plan_sha256=basis["plan_sha256"],
                          report=str(report), report_sha256=gate.file_sha(report),
                          txt_sha256=gate.sha(rendered), **binding_hashes)
    gate.need(capture_basis == expected_basis, "api_visual_capture_not_bound_to_current_get")
    queue, report_sha, _, paste_sha = txt_visual.evidence_queue(report, rendered, plan, args.width)
    if not full_review.is_file():
        return step("full_review", ["full-review.json"], "对照来源逐卡看全量截图，记录全部分段，保存实看回执。")
    review = gate.read(full_review)
    gate.need(all(review.get(k) == v for k, v in binding_hashes.items()), "api_visual_review_not_bound_to_current_get")
    txt_visual.verify_review(full_review, queue, gate.sha(rendered), gate.file_sha(plan_path), report_sha, paste_sha)
    return step("verify_delivery", ["delivery.json"], "用原 G4 verify 验证并落全量回执。",
                command("check_api_visual.py", "verify", *api_args, "--txt", evidence_txt,
                        "--report", report, "--review", full_review))


def add_options(next_step, *, width=375):
    next_step.add_argument("--batch", type=Path, required=True)
    for field in ("pilot-report", "prewrite-report", "preview-report", "visual-report", "visual-txt", "media-manifest"):
        next_step.add_argument("--" + field, type=Path)
    next_step.add_argument("--width", type=txt_visual.card_width_arg, default=width)
    next_step.add_argument("--offline", action="store_true")
    next_step.add_argument("--pilot-review-mode", choices=("preview", "client"), default="preview")


def evaluate(args):
    out = {"schema": 1, "read_only": True}
    try:
        inspect(args, out)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, zipfile.BadZipFile) as error:
        advice = {
            "local_pilot": "核对试卡报告和回执；缺失或过期时重新截图，保留旧证据，不写卡。",
            "get_snapshots": "用已知身份做独立 GET 并核对快照；不要重发写入。",
            "preview_pilot": "核对写后试卡报告；失败或旧证据请重新取证并看图，不写卡或重发。",
            "full_delivery": "核对写前证据及当前独立回读，只复审异常，不重发写入。",
        }
        out.update(status="blocked", stage=out.get("checking", "invalid_batch_evidence"),
                   missing=["valid_current_evidence"], reason=str(error),
                   next={"action": advice.get(out.get("checking"),
                                              "先诊断并修复或重新取得当前证据；保留旧记录，不写卡或重发。")})
    out.pop("checking", None)
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    add_options(sub.add_parser("next", aliases=["status"]))
    out = evaluate(parser.parse_args(argv))
    print(json.dumps(out, ensure_ascii=True))
    return 2 if out["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
