"""Visual gate for normalized, independently read-back API cards. Never calls Markji."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import change_journal as journal
import check_txt_visual as visual


CHAPTER = "API 回读取证"


def plan_cards(plan):
    cards = visual.entries(plan)
    keys = [card.get("key") for card in cards]
    visual.need(all(visual.nonblank(k) for k in keys) and len(set(keys)) == len(keys)
                and all(card["chapter"] == CHAPTER for card in cards),
                f"API 清单需有唯一稳定键 key，取证章节统一为「{CHAPTER}」", 2)
    return cards, keys


def timepoint(value):
    moment = datetime.fromisoformat(value)
    visual.need(moment.tzinfo is not None, "回读记录缺少带时区的时间")
    return moment


def resolve_journals(paths, keys, *, subset=False):
    visual.need(len(set(path.resolve() for path in paths)) == len(paths), "不能重复关联同一变更清单", 2)
    targets, hashes, last_repair = {}, [], None
    account = None
    for index, path in enumerate(paths):
        state, sha = visual.load(path)
        journal.validate_journal(state)
        hashes.append(sha)
        items = {i["key"]: i for i in state["items"] if i["operation"] in ("create", "update")}
        if index == 0:
            visual.need(list(items) == keys, "API 变更清单与原制作清单的目标或顺序不同", 2)
            targets.update(items)
            account = state["account_alias"]
            continue
        visual.need(items and len(items) == len(state["items"]) and account == state["account_alias"],
                    "修复清单只能包含同一账户下对原目标的正文更新", 2)
        for key, item in items.items():
            earlier = targets.get(key)
            previous = dict(earlier["expected"], card_id=earlier["bound_card_id"]) if earlier else None
            visual.need(earlier and earlier["status"] == "verified" and item["operation"] == "update"
                        and {field: item["baseline"][field] for field in journal.FIELDS} == previous,
                        "修复清单含新目标、换卡或基线不符；不能覆盖原批次", 2)
            for event in item["history"]:
                if event["state"] in ("written", "uncertain"):
                    when = timepoint(event["at"])
                    last_repair = when if last_repair is None else max(when, last_repair)
            targets[key] = item
    if last_repair is not None and not subset:
        for item in targets.values():
            check = item["verification"]
            visual.need(check and timepoint(check["checked_at"]) >= last_repair,
                        "修复写入后尚未对全批做独立 GET；只重读，不重发写入", 2)
    return targets, hashes


def journal_digest(hashes):
    return hashes[0] if len(hashes) == 1 else visual.digest("\n".join(hashes).encode("ascii"))


def checked_snapshot(item, raw, n):
    visual.need(item["status"] == "verified", f"第 {n} 张尚无一致的独立 GET 回读", 2)
    snapshot = journal.snapshot(raw)
    content = snapshot["content"]
    raw_sha = visual.digest(content.encode("utf-8"))
    observed = {field: snapshot[field] for field in journal.FIELDS if field != "content"}
    observed.update(content_length=len(content), content_sha256=raw_sha)
    expected = dict(item["expected"], card_id=item["bound_card_id"])
    visual.need(snapshot == expected and observed == item["verification"]["observed"],
                f"第 {n} 张独立 GET 快照与本次回读记录不一致", 2)
    visual.need(snapshot["grammar_version"] == 3, f"第 {n} 张语法版本未验，不能套用 v3 卡面")
    return snapshot, raw_sha


def prepare(plan, journal_paths, snapshots_path, *, subset=False, selected=None):
    cards, keys = plan_cards(plan)
    targets, hashes = resolve_journals(journal_paths, keys, subset=subset)
    data, snapshots_sha = visual.load(snapshots_path)
    snapshots = data.get("cards")
    visual.need(set(data) == {"schema", "cards"} and data["schema"] == 1
                and isinstance(snapshots, dict)
                and (set(snapshots) <= set(keys) if subset or selected is not None else set(snapshots) == set(keys)),
                "独立 GET 快照必须覆盖且仅覆盖制作清单的卡片", 2)
    bodies, mapping, seen = [], [], set()
    for card, key in zip(cards, keys):
        n = card["card"]
        item = targets[key]
        if subset and (key not in snapshots or item["status"] != "verified"):
            continue
        if selected is not None and key not in selected:
            continue
        visual.need(key in snapshots, f"第 {n} 张缺少独立 GET 快照", 2)
        snapshot, raw_sha = checked_snapshot(item, snapshots[key], n)
        content = snapshot["content"]
        identity = (snapshot["deck_id"], snapshot["card_id"])
        visual.need(identity not in seen, "重复的 API 卡片身份", 2)
        seen.add(identity)
        body = content.replace("\r\n", "\n").replace("\r", "\n")
        visual.need(body.strip() and not any(line.lstrip(" \t").startswith("###")
                    or re.fullmatch(r"[ \t]*===[ \t]*", line)
                    for line in body.split("\n")),
                    f"第 {n} 张正文与 TXT 取证容器冲突，未验；不要为取证改写回读正文")
        bodies.append(body)
        mapping.append(dict(card=len(mapping) + 1, original_card=n, key=key, deck_id=snapshot["deck_id"], chapter_id=snapshot["chapter_id"],
                            card_id=snapshot["card_id"], content_sha256=raw_sha))
    visual.need(bodies, "没有同时具备 verified 状态和独立 GET 快照的卡片")
    rendered = ("牌组名称：API 回读取证\n牌组简介：仅作本地视觉检查，不是导入稿\n"
                f"### {CHAPTER}\n" + "\n===\n".join(bodies) + "\n===\n").encode("utf-8")
    return rendered, dict(api_journal_sha256=journal_digest(hashes), api_snapshots_sha256=snapshots_sha), mapping


def main(args):
    if args.command == "reconcile":
        from readback_gate import reconcile
        return reconcile(args)
    plan, plan_sha = visual.load(args.plan)
    cards, _ = plan_cards(plan)
    if args.command == "check-plan":
        return dict(status="plan_ready", plan_sha256=plan_sha, cards=len(cards)), 0
    from api_batch_gate import gate_dir
    binding_path = gate_dir(args.journal[0]) / "binding.json"
    if binding_path.is_file() and "review_policy_sha256" in visual.load(binding_path)[0]:
        raise visual.GateError("新版批次请用 reconcile：仅异常卡需要截图", 2)
    subset = getattr(args, "verified_subset", False)
    pilot = getattr(args, "expansion_pilot", False)
    if pilot:
        from api_batch_gate import expansion_capture_inputs
        rendered, basis, mapping, scope, scope_sha = expansion_capture_inputs(
            args.journal, args.snapshots, args.plan, plan, plan_sha)
        args.visual_plan_override = scope, scope_sha
        args.visual_scope_total = len(mapping)
    else:
        rendered, basis, mapping = prepare(plan, args.journal, args.snapshots, subset=subset)
    if subset:
        args.visual_scope_total = len(mapping)
        scope = dict(schema=1, cards=[dict(cards[row["original_card"] - 1], card=row["card"]) for row in mapping],
                     purpose="verified_subset", full_plan_sha256=plan_sha)
        args.visual_plan_override = (scope, visual.digest(json.dumps(scope, ensure_ascii=False, sort_keys=True).encode("utf-8")))
        basis["api_original_plan_sha256"] = plan_sha
    if args.command == "capture":
        args.output.mkdir(parents=True, exist_ok=True)
        run = Path(tempfile.mkdtemp(prefix="api-visual-", dir=args.output.resolve()))
        args.output = run
        args.txt = run / "readback-evidence.txt"
        with args.txt.open("xb") as f:
            f.write(rendered)
    else:
        visual.need(args.txt.read_bytes() == rendered,
                    "API 回读内容与取证稿不同，旧截图不能用于交付", 2)
        review, _ = visual.load(args.review)
        visual.need(all(review.get(k) == v for k, v in basis.items()),
                    "视觉记录不属于这版 API 变更清单和独立 GET 快照", 2)
    args.legacy_readback = True
    result, code = visual.main(args)
    visual.need(args.txt.read_bytes() == rendered and
                result.get("txt_sha256", visual.digest(rendered)) == visual.digest(rendered),
                "API 取证稿在验收中变化，须重截并复验", 2)
    if pilot:
        _, current, _, _, _ = expansion_capture_inputs(args.journal, args.snapshots, args.plan, plan, plan_sha)
        visual.need(current == basis, "试卡回读证据已变化，须重截并复验", 2)
    else:
        visual.need(journal_digest([visual.digest(path.read_bytes()) for path in args.journal]) == basis["api_journal_sha256"]
                    and visual.digest(args.snapshots.read_bytes()) == basis["api_snapshots_sha256"],
                    "API 回读或变更清单已变化，须重截并复验", 2)
    visual.need(visual.digest(args.plan.read_bytes()) == plan_sha,
                "制作清单在验收中变化，须重截并复验", 2)
    result.pop("web_paste", None)
    result.update(basis, evidence_txt=str(args.txt.resolve()), route="api_readback",
                  readback_basis="caller_supplied_independent_get", card_mapping=mapping)
    for row in result.get("queue", []):
        row.update(mapping[row["card"] - 1])
    if (args.command == "capture" and not subset and result.get("report")
            and (not pilot or result["status"] == "awaiting_visual_review")):
        report_path = Path(result["report"]).resolve()
        _, report_sha = visual.load(report_path)
        visual.need(result.get("report_sha256", report_sha) == report_sha,
                    "截图报告在取证期间变化，须重截", 2)
        with (args.txt.parent / "api-capture-basis.json").open("x", encoding="utf-8") as handle:
            json.dump(dict(schema=1, scope="expansion_pilot" if pilot else "full", plan_sha256=plan_sha, report=str(report_path),
                           report_sha256=report_sha, txt_sha256=visual.digest(rendered), **basis),
                      handle, ensure_ascii=False)
    if pilot:
        result.update(scope="expansion_pilot", scoped_cards=len(mapping), total_batch_cards=len(cards),
                      guarded_delivery=False)
        return result, code
    if subset:
        result.update(scope="verified_subset", scoped_cards=len(mapping), total_batch_cards=len(cards),
                      guarded_delivery=False)
        if args.command == "verify" and code == 0:
            return {**result, "status": "subset_reviewed"}, 3
        return result, code
    if args.command == "verify" and code == 0:
        from api_batch_gate import retain_delivery
        if retain_delivery(args.journal, args.snapshots, result):
            result["guarded_delivery"] = True
        else:
            result["guarded_delivery"] = False
    return result, code


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check-plan").add_argument("plan", type=Path)
    reconcile = commands.add_parser("reconcile", help="独立回读全量比对；仅异常卡生成诊断截图")
    reconcile.add_argument("--journal", type=Path, required=True)
    reconcile.add_argument("--pilot", action="store_true")
    reconcile.add_argument("--repair-journal", type=Path, action="append", default=[])
    reconcile.add_argument("--snapshots", type=Path)
    reconcile.add_argument("--output", type=Path, required=True)
    reconcile.add_argument("--offline", action="store_true")
    reconcile.add_argument("--width", type=visual.card_width_arg, default=375)
    reconcile.add_argument("--media-manifest", type=Path)
    reconcile.add_argument("--jobs", type=int, choices=range(1, 5))
    reconcile.set_defaults(renderer=None)
    for field in ("txt", "report", "review"):
        reconcile.add_argument("--" + field, type=Path)
    capture = commands.add_parser("capture")
    verify = commands.add_parser("verify")
    for command in (capture, verify):
        modes = command.add_mutually_exclusive_group()
        modes.add_argument("--verified-subset", action="store_true",
                             help="只取证已有独立快照的 verified 卡；不会签整批回执")
        if command is capture:
            modes.add_argument("--expansion-pilot", action="store_true",
                               help="只截当前批次绑定且已独立回读的试卡；供 approve-preview 使用")
        for f in ("plan", "snapshots"):
            command.add_argument("--" + f, type=Path, required=True)
        command.add_argument("--journal", type=Path, action="append", required=True)
        command.add_argument("--width", type=visual.card_width_arg)
    capture.add_argument("--output", type=Path, required=True)
    capture.add_argument("--renderer")
    capture.add_argument("--offline", action="store_true")
    capture.add_argument("--media-manifest", type=Path)
    capture.add_argument("--jobs", type=int, choices=range(1, 5))
    capture.set_defaults(member="pro")
    for f in ("txt", "report", "review"):
        verify.add_argument("--" + f, type=Path, required=True)
    try:
        from visual_progress import run_with_visual_progress
        args = parser.parse_args()
        if getattr(args, "expansion_pilot", False) and args.width is None:
            args.width = 375
        result, code = run_with_visual_progress(args, main)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.TimeoutExpired) as exc:
        code = exc.code if isinstance(exc, visual.GateError) else 3
        result = dict(status="block" if code == 2 else "unverified", reason=str(exc))
    print(json.dumps(result, ensure_ascii=True))
    return code


if __name__ == "__main__":
    sys.exit(cli())
