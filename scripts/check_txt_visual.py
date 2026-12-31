"""Memo-Cardest G4: collect and verify plain TXT visual evidence. Never uploads."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

BUNDLED = Path(__file__).resolve().parent / "markji-preview" / "markji-preview.cjs"


if __name__ == "__main__":
    # review_ledger imports this module too; keep a single exception type.
    sys.modules["check_txt_visual"] = sys.modules[__name__]


class GateError(ValueError):
    def __init__(self, message, code=3):
        super().__init__(message)
        self.code = code


def need(value, message, code=3):
    if not value:
        raise GateError(message, code)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load(path):
    data = path.read_bytes()
    obj = json.loads(data.decode("utf-8-sig"))
    need(isinstance(obj, dict), f"{path.name}: 需要 JSON 对象")
    return obj, digest(data)


def nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def verify_examples(plan, route=None):
    import word_examples
    if route is not None and (route.get("kind") == "word" or "word_examples" in route or "word_examples" in plan):
        need(plan.get("word_examples") == route.get("word_examples") and "word_examples" in plan,
             "例句清单与来源盘点不符", 2)
    try:
        return word_examples.inventory(plan, len(plan["cards"]))
    except ValueError as error:
        raise GateError(str(error), 2) from error


def entries(plan):
    cards = plan.get("cards")
    need(plan.get("schema") == 1 and isinstance(cards, list) and cards, "缺少生成前的卡片清单")
    for number, card in enumerate(cards, 1):
        need(isinstance(card, dict) and card.get("card") == number
             and "chapter" in card and (card["chapter"] is None or nonblank(card["chapter"]))
             and nonblank(card.get("source_ref")), f"清单第 {number} 张：卡号、章节或来源无效")
        for side in ("front", "back"):
            anchors = card.get(side)
            need(isinstance(anchors, list) and (anchors or side == "back")
                 and all(nonblank(a) for a in anchors), f"清单第 {number} 张：{side} 缺少有效锚点")
    verify_examples(plan)
    return cards


def expected_body(lines, expected, actual, examples=None):
    number = expected["card"]
    start, end = actual.get("sourceLine"), actual.get("sourceLastLine")
    need(type(start) is int and type(end) is int and 1 <= start <= end <= len(lines),
         f"第 {number} 张：报告原文范围无效")
    raw = lines[start - 1:end]
    dividers = [i for i, line in enumerate(raw) if line.strip(" \t") == "---"]
    count = 1 if expected["back"] else 0
    need(len(dividers) == count, f"第 {number} 张：答案线与制作清单不一致", 2)
    sides = {"front": "\n".join(raw[:dividers[0]] if count else raw),
             "back": "\n".join(raw[dividers[0] + 1:]) if count else ""}
    if examples:
        import word_examples
        try:
            word_examples.check_back(examples.get(number, []), sides["back"])
        except ValueError as error:
            raise GateError(f"第 {number} 张：{error}", 2) from error
    for side, text in sides.items():
        cursor = 0
        for anchor in expected[side]:
            match = text.find(anchor, cursor)
            need(match >= 0, f"第 {number} 张 {side}：正文缺失、顺序或所在面不符（{expected['source_ref']}）", 2)
            cursor = match + len(anchor)
    return start, end


def media_key(item):
    value, side, state, index = (item.get(k) for k in ("value", "side", "state", "imageIndex"))
    need(nonblank(value) and side in ("front", "back") and state in (None, "hidden", "revealed")
         and type(index) is int and index >= 0, "截图报告的图片引用无效")
    return (value, side, state, index)


def image_evidence(ref, parts):
    key = media_key(ref)
    value, side, state, index = key
    box, edge, hashes, flags = None, None, [], set()
    for part in parts:
        found = [image for image in part.get("imageLocations", []) if media_key(image) == key]
        need(len(found) == 1 and part.get("imageCapture") == "decode_then_paint",
             f"第 {ref['card']} 张图片 {value} 缺同次解码截图证据")
        loc = found[0]
        top, bottom, sha = (loc.get(k) for k in ("imageTop", "imageBottom", "imageSha256"))
        need(loc.get("clipped") is False and type(top) is int and type(bottom) is int
             and part["top"] <= top < bottom <= part["bottom"] and sha == ref.get("imageSha256")
             and isinstance(sha, str) and re.fullmatch(r"[a-f0-9]{64}", sha),
             f"第 {ref['card']} 张图片 {value} 裁切或来源字节未绑定")
        if box is None:
            box, edge = (top, bottom, sha), top
        need(box == (top, bottom, sha), f"第 {ref['card']} 张图片 {value} 在分段间变化")
        start, end = max(top, part["coveredFrom"]), min(bottom, part["coveredTo"])
        if start < end:
            need(start <= edge and any(r.get("side") == side and r.get("state") == state
                                      for r in part.get("regions", [])),
                 f"第 {ref['card']} 张图片 {value} 缺分段或所在面不符")
            edge = max(edge, end)
            hashes.append(part["pngSha256"])
        flags.update(loc.get("layout", {}).get("flags", []))
    need(box and edge == box[1] and hashes, f"第 {ref['card']} 张图片 {value} 未完整取证")
    return dict(id=value, side=side, state=state, image_index=index, image_sha256=box[2],
                png_sha256=hashes, layout_notes=sorted(flags))


def client_scope(report):
    checks, refs = report.get("clientChecks", []), report.get("mediaReferences", [])
    need(isinstance(checks, list) and isinstance(refs, list), "报告的客户端未验／图片清单无效")
    need(all(isinstance(c, dict) and c.get("officialStatus") == "not_checked"
             and c.get("kind") in ("choice_interaction_unverified", "image_origin_unverified",
                                   "audio_playback_unverified")
             for c in checks), "只允许将学习端选择交互、线上图片和音频播放列为独立未验项")
    images = [x for x in checks if x["kind"] == "image_origin_unverified"]
    def key(item):
        need(isinstance(item, dict) and type(item.get("card")) is int, "报告的图片卡号无效")
        return item["card"], media_key(item)
    ref_keys = Counter(map(key, refs))
    need(all(count == 1 for count in ref_keys.values()) and ref_keys == Counter(map(key, images)),
         "并非每处图片引用都有独立的本地截图证据")
    return checks, images


def evidence_queue(report_path, txt, plan, required_width=None, *, include_client_scope=False,
                   recover_incomplete=False):
    report, report_sha = load(report_path)
    need(report.get("inputSha256") == digest(txt), "TXT 已变更，旧截图不能用于交付", 2)
    need(report.get("cardRenderer") == "official-web-editor", "不是官网卡面组件的截图；请重新取证")
    need(report.get("origin") in ("fresh", "offline-snapshot"), "自动回退的缓存不能放行；请联网重试或明确选择 --offline")
    engine = report.get("engine", {})
    files = engine.get("files", {})
    assets = report.get("cardRendererAssets", {})
    is_sha = lambda value: isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
    polyfills = assets.get("polyfillsSha256")
    need(engine.get("origin") == "https://www.markji.com"
         and is_sha(files.get(engine.get("parser", {}).get("file")))
         and is_sha(files.get(engine.get("renderer")))
         and is_sha(assets.get("stylesSha256")) and is_sha(polyfills)
         and any(name.startswith("polyfills-") and value == polyfills for name, value in files.items()),
         "官网解析器、卡面组件或样式的版本证据缺失")
    gate = report.get("gate", {})
    need(gate.get("verdict") != "block", "本地自动预检发现错误；先修复并重截", 2)
    # Recovery extracts candidates only. Verification never opts into this branch.
    verdict = "unverified" if recover_incomplete else "pass"
    need(gate.get("verdict") == verdict and gate.get("inputChanged") is False
         and gate.get("countAndAnswerLinesMatch") is True and report.get("findings") == [],
         "本地自动预检未通过或含未验项")
    if recover_incomplete:
        need(gate.get("blocking") == [] and gate.get("unverified") == []
             and gate.get("lint", {}).get("errors") == [], "存在非截图故障，不能断点补图")
    shots = report.get("screenshots", {})
    card_width = shots.get("cardWidth")
    need(card_width is None or (type(card_width) is int and 320 <= card_width <= 900), "取证报告的卡面宽度无效")
    need(required_width is None or card_width == required_width, "不是指定卡面宽度的截图，请重新取证")
    need(shots.get("scope") == "all_cards" and shots.get("allCardsCaptured") is (not recover_incomplete)
         and shots.get("inputChanged") is False, "只接受覆盖整份 TXT 的 --gate --all 报告")
    cards = entries(plan)
    examples = verify_examples(plan)
    client_checks, local_images = client_scope(report)
    need(all(type(c.get("card")) is int and 1 <= c["card"] <= len(cards)
             and c.get("side") in ("front", "back") for c in client_checks),
         "报告的客户端未验项不属于当前批次")
    images_by_card = {}
    for image in local_images:
        images_by_card.setdefault(image["card"], []).append(image)
    actual = report.get("inventory")
    need(isinstance(actual, list) and len(actual) == report.get("cards") == len(cards),
         "最终 TXT 卡数与制作清单不一致", 2)
    evidence = shots.get("evidence")
    need(isinstance(evidence, list) and len(evidence) == len(cards), "截图卡数不完整")
    lines = txt.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    queue, last = [], 0
    for expected, actual_card, record in zip(cards, actual, evidence):
        number = expected["card"]
        need(actual_card.get("card") == number and actual_card.get("chapter") == expected["chapter"],
             f"第 {number} 张：卡号、章节或顺序与制作清单不一致", 2)
        src_start, src_end = expected_body(lines, expected, actual_card, examples)
        need(src_start > last, f"第 {number} 张：原文范围交叠或乱序")
        last = src_end
        parts = record.get("segments")
        if recover_incomplete and record.get("card") == number and record.get("complete") is False:
            queue.append(None)
            continue
        need(record.get("card") == number and record.get("complete") is True
             and not record.get("error") and isinstance(parts, list) and parts, f"第 {number} 张缺截图或截图不完整")
        top, bottom = parts[0].get("top"), parts[0].get("bottom")
        need(type(top) is int and type(bottom) is int and 0 <= top < bottom, f"第 {number} 张卡面边界无效")
        edge, seen_sides, hashes, paths = top, set(), [], []
        for index, part in enumerate(parts, 1):
            name = f"card-{number:03d}" + (f"-part-{index:02d}" if index > 1 else "") + ".png"
            file = report_path.parent / name
            need(file.resolve().parent == report_path.parent and Path(part.get("path", "")).resolve() == file.resolve()
                 and part.get("file") == name and part.get("card") == number, f"第 {number} 张第 {index} 段截图路径不匹配")
            png = file.read_bytes()
            png_sha = digest(png)
            need(png.startswith(b"\x89PNG\r\n\x1a\n") and len(png) >= 33 and png_sha == part.get("pngSha256"),
                 f"第 {number} 张第 {index} 段截图被替换或损坏")
            need(part.get("pixelStatus") == "varied",
                 f"第 {number} 张第 {index} 段是单色截图或缺少像素证据，请重新取证")
            width = int.from_bytes(png[16:20], "big")
            view_width = part.get("viewWidth")
            need(width == part.get("pngWidth") and part.get("cardWidth") == card_width
                 and type(view_width) is int and view_width > 0
                 and (width == card_width if card_width is not None else width >= view_width),
                 f"第 {number} 张第 {index} 段截图宽度不符")
            height = int.from_bytes(png[20:24], "big")
            start, end, offset = part.get("coveredFrom"), part.get("coveredTo"), part.get("y")
            sides = part.get("sides")
            need(all(type(x) is int for x in (start, end, offset))
                 and part.get("top") == top and part.get("bottom") == bottom and 0 <= offset
                 and start == max(top, offset) and top <= start <= edge < end <= bottom
                 and end - offset == height == part.get("pngHeight") and part.get("horizontallyClipped") is False
                 and isinstance(sides, list) and all(x in ("front", "back") for x in sides),
                 f"第 {number} 张第 {index} 段截图缺段、横向溢出或几何覆盖不完整")
            edge = end
            seen_sides.update(sides)
            hashes.append(png_sha)
            paths.append(str(file))
        required = {"front", "back"} if expected["back"] else {"front"}
        need(edge == bottom and seen_sides == required, f"第 {number} 张未覆盖全部卡面")
        media = [image_evidence(ref, parts) for ref in images_by_card.get(number, [])]
        media_keys = {(r["id"], r["side"], r["state"], r["image_index"]) for r in media}
        need(all({media_key(x) for x in p.get("imageLocations", [])} == media_keys for p in parts)
             and all(r["side"] in required for r in media), f"第 {number} 张图片取证与清单不符")
        media.sort(key=lambda x: (x["image_index"], x["state"] or ""))
        queue.append(dict(card=number, source_ref=expected["source_ref"], sides=sorted(required),
                          screenshot_paths=paths, png_sha256=hashes, **({"media": media} if media else {})))
    web = report.get("webImport", {})
    need(web.get("splitter") == "official-web-default" and web.get("disagreements") == []
         and is_sha(web.get("editorSha256")) and web["editorSha256"] == engine.get("editorSha256")
         and web.get("cardCount") == len(cards),
         "缺少官网默认分卡对账，或分卡不一致；请重新取证")
    fields = ("chapter", "sourceLine", "sourceLastLine")
    need(web.get("inventory") == [{field: card[field] for field in fields} for card in actual],
         "官网分卡的章节、原文范围或顺序与逐卡证据不一致")
    paste = report_path.parent / "web-paste.txt"
    need(nonblank(web.get("webPastePath")) and paste.resolve().parent == report_path.parent
         and Path(web["webPastePath"]).resolve() == paste.resolve() and paste.is_file(),
         "缺少本次取证的网页粘贴稿")
    paste_sha = digest(paste.read_bytes())
    need(paste_sha == web.get("webPasteSha256"), "网页粘贴稿在取证后被修改，请重新取证")
    result = (queue, report_sha, paste, paste_sha)
    return (*result, client_checks) if include_client_scope else result


def verify_review(path, queue, txt_sha, plan_sha, report_sha, paste_sha):
    review, _ = load(path)
    need(review.get("schema") == 1 and review.get("txt_sha256") == txt_sha
         and review.get("plan_sha256") == plan_sha and review.get("report_sha256") == report_sha,
         "视觉记录不属于这版 TXT、制作清单或截图报告")
    need(review.get("web_paste_sha256") == paste_sha, "视觉记录不属于这版网页粘贴稿")
    cards = review.get("cards")
    need(isinstance(cards, list) and len(cards) == len(queue), "未逐卡记录视觉结果")
    for card, expected in zip(cards, queue):
        verify_card(card, expected)
    verify_feedback(path, review)


def verify_card(card, expected):
    n = expected["card"]
    need(isinstance(card, dict) and card.get("card") == n and card.get("verdict") == "pass"
         and card.get("seen_png_sha256") == expected["png_sha256"]
         and all(nonblank(card.get(side)) for side in expected["sides"]),
         f"第 {n} 张未完成视觉验收或未覆盖全部截图")
    images, required = card.get("media", []), expected.get("media", [])
    need(isinstance(images, list) and len(images) == len(required),
         f"第 {n} 张未逐处记录图片的实际显示")
    for seen, expected_image in zip(images, required):
        keys = ("id", "side", "state", "image_index", "image_sha256", "png_sha256")
        need(isinstance(seen, dict) and all(k in seen and seen[k] == expected_image[k] for k in keys)
             and nonblank(seen.get("observation")),
             f"第 {n} 张图片 {expected_image['id']} 的视觉记录不完整或不是本次截图")


def verify_feedback(path, review):
    feedback = review.get("feedback")
    found = review.get("self_errors_found")
    need(type(found) is bool and isinstance(feedback, list) and bool(feedback) == found,
         "发现自身错误必须保留反馈 Markdown；无错误也须如实申报")
    for entry in feedback:
        need(nonblank(entry), "反馈 Markdown 路径无效")
        md = (path.parent / entry).resolve()
        need(md.suffix.lower() == ".md" and md.is_file(), "缺少犯错反馈 Markdown")
        text = md.read_text(encoding="utf-8-sig")
        chunks = re.split(r"^## ([^\n]+)\n", text, flags=re.M)
        sections = dict(zip(chunks[1::2], chunks[2::2]))
        need(all(nonblank(sections.get(section)) for section in
                 ("问题与证据", "修复与复验", "技能修改建议")), f"反馈缺证据、复验或技能修改建议：{md.name}")


def locate(renderer):
    value = renderer or os.environ.get("MARKJI_PREVIEW_CLI")
    if not value and BUNDLED.is_file():
        return BUNDLED
    if not value:
        local = os.environ.get("LOCALAPPDATA")
        config = ((Path(local) / "MemoCardest") if local else (Path.home() / ".config" / "memo-cardest")) / "markji-preview-cli.txt"
        if config.is_file():
            value = config.read_text(encoding="utf-8-sig").strip()
    path = Path(value) if value else None
    need(path and path.is_absolute() and path.is_file(),
         "未配置本地 Markji 预览 CLI；用 --renderer 提供可信绝对路径，不能跳过逐卡验收")
    return path.resolve()


def capture_triage(report, txt_sha):
    """Return a short diagnostic queue, never a visual-review receipt."""
    need(report.get("inputSha256") == txt_sha
         and report.get("screenshots", {}).get("inputChanged") is False,
         "TXT 已变更，不能按旧报告的位置修稿", 2)
    findings = report.get("findings", [])
    need(isinstance(findings, list) and all(isinstance(item, dict) for item in findings),
         "截图报告的问题列表无效")
    fields = ("card", "side", "state", "kind", "value", "imageFailureCause",
              "localStatus", "sourceRange", "screenshotPaths")
    missing = {f["value"] for f in findings if f.get("kind") in ("image_unverified", "local_image_failed")
               and isinstance(f.get("value"), str)}
    return dict(finding_count=len(findings), media_ids_needing_evidence=len(missing), triage=[
        {key: finding[key] for key in fields if key in finding} for finding in findings[:12]
    ])


def main(args):
    plan, plan_sha = getattr(args, "visual_plan_override", None) or load(args.plan)
    entries(plan)
    if args.command == "check-plan":
        return dict(status="plan_ready", plan_sha256=plan_sha, cards=len(plan["cards"])), 0
    txt = args.txt.read_bytes()
    txt_sha = digest(txt)
    import review_ledger as ledger
    legacy = getattr(args, "legacy_readback", False) or (
        args.plan.parent.name.endswith(".g4") and "review_policy_sha256" not in plan
        and (args.plan.parent / "binding.json").is_file()
        and "review_policy_sha256" not in load(args.plan.parent / "binding.json")[0])
    phase = "readback_exceptions" if plan.get("diagnostic_only") else getattr(args, "review_phase", "prewrite")
    if args.command == "capture":
        cli = locate(args.renderer)
        cmd = ["node", str(cli), str(args.txt.resolve()), str(args.output.resolve()), "--gate", "--all", "--official-card"]
        candidates = None
        refresh = set(getattr(args, "recapture", None) or [])
        need(all(1 <= n <= len(plan["cards"]) for n in refresh), "指定重截卡号超出清单范围", 2)
        if (cli == BUNDLED and not legacy and phase == "prewrite"
                and not getattr(args, "recapture_all", False)):
            from capture_reuse import select
            candidates = select(args, plan, txt, refresh)
            if candidates:
                cmd.append("--reuse-stdin")
        elif getattr(args, "resume_report", None):
            raise GateError("只允许内置渲染器在同一写前阶段补图")
        if candidates:
            count = sum(bool(card) for card in candidates["cards"])
            label = {"api_preview": "本地预览", "incomplete_report": "中断报告", "same_task": "同任务存档"}
            print(f"取证来源：{label[candidates['source']]}，可核对 {count}/{len(plan['cards'])} 张旧图；"
                  "最终重截数以 capture_stats 为准。", file=sys.stderr)
        if args.offline:
            cmd.append("--offline")
        if args.width is not None:
            cmd.extend(("--width", str(args.width)))
        if getattr(args, "media_manifest", None) is not None:
            cmd.extend(("--media-manifest", str(args.media_manifest.resolve())))
        if getattr(args, "jobs", None) is not None:
            cmd.extend(("--jobs", str(args.jobs)))
        env = {**os.environ, "MARKJI_MEMBER": args.member, "MARKJI_PYTHON": sys.executable}
        env.pop("MEMO_VISUAL_CAPTURE_COUNT", None)
        progress_file = getattr(args, "visual_progress_file", None)
        if progress_file is not None:
            env["MEMO_VISUAL_CAPTURE_COUNT"] = str(progress_file)
        done = subprocess.run(cmd, env=env, input=json.dumps(candidates) if candidates else None,
                              capture_output=True, encoding="utf-8", errors="replace", timeout=3600)
        if not done.stdout.strip():
            raise GateError("截图 CLI 无报告：" + done.stderr.strip())
        summary = json.loads(done.stdout)
        update = summary.get("previewUpdate")
        if candidates and "captureStats" in summary:
            summary["captureStats"].update(source=candidates["source"], source_report=candidates["report"])
        args.report = Path(summary["report"])
        if summary.get("origin") == "fallback-snapshot":
            return dict(status="unverified", report=str(args.report),
                        reason="官网获取失败，自动回退缓存不能放行；请联网重试或明确选择 --offline"), 3
        if done.returncode:
            failed_report, _ = load(args.report)
            need(digest(args.txt.read_bytes()) == txt_sha, "TXT 已变更，不能按旧报告的位置修稿", 2)
            return dict(status="block" if done.returncode == 2 else "unverified",
                        report=str(args.report), preview_update=update, automated=summary.get("verdict"), txt_sha256=txt_sha,
                        capture_stats=summary.get("captureStats"),
                        **capture_triage(failed_report, txt_sha)), 2 if done.returncode == 2 else 3
    report = args.report.resolve()
    try:
        queue, report_sha, paste, paste_sha, scope = evidence_queue(
            report, args.txt.read_bytes(), plan, args.width, include_client_scope=True)
        need(digest(args.txt.read_bytes()) == txt_sha, "TXT 在验收过程中被修改", 2)
        need(getattr(args, "visual_plan_override", None) or digest(args.plan.read_bytes()) == plan_sha,
             "验收期间计划已变化")
        result = dict(report=str(report), txt_sha256=txt_sha, plan_sha256=plan_sha, report_sha256=report_sha,
                      web_paste=str(paste), web_paste_sha256=paste_sha, client_preview="not_checked")
        if scope:
            result["client_checks_not_checked"] = dict(Counter(c["kind"] for c in scope))
        if args.command == "capture" and update:
            result["preview_update"] = update
        if args.command == "capture" and "captureStats" in summary:
            result["capture_stats"] = summary["captureStats"]
        if not legacy:
            if plan.get("diagnostic_only"):
                need(digest(args.plan.with_name("comparison.json").read_bytes()) == plan["readback_sha256"],
                     "异常回读比较结果已变化，不能复用")
            root, binding = ledger.context(args.plan, plan, txt, report, queue, phase)
            binding.update(txt_sha256=txt_sha, plan_sha256=plan_sha, report_sha256=report_sha,
                           web_paste_sha256=paste_sha, **getattr(args, "extra_binding", {}))
            result.update(review_binding=binding, reviews_dir=str(root))
            reused = {}
            if phase == "prewrite" and not getattr(args, "visual_plan_override", None):
                from capture_reuse import api_observations
                reused = api_observations(args.plan, plan, txt, load(report)[0], queue)
            if args.command == "capture" or args.review is None:
                ledger.archive_capture(root, binding, queue, report)
                todo = ledger.pending(root, queue, reused)
                return {**result, "status": "awaiting_visual_review", "queue": todo,
                        "total_cards": len(queue), "reviewed_cards": len(queue) - len(todo), "reused": len(queue) - len(todo)}, 3
            try:
                seal = ledger.review(root, binding, queue, args.review.resolve(), report, write=True, reused=reused)
            except ledger.IncompleteReview as exc:
                # Report a checkpoint only after validating and storing the entire submission.
                return dict(result, status="awaiting_visual_review", total_cards=len(queue),
                            reviewed_cards=len(queue) - len(exc.missing), remaining=len(exc.missing),
                            next_key=exc.missing[0]), 3
            result.update(visual_receipt=seal)
            if plan.get("diagnostic_only"):
                return dict(result, status="diagnostic_reviewed", guarded_delivery=False,
                            reason="仅异常诊断完成；解决数据差异并重新独立回读"), 3
        elif args.command == "capture" or args.review is None:
            return {**result, "status": "awaiting_visual_review", "queue": queue, "legacy": True}, 3
        else:
            verify_review(args.review.resolve(), queue, txt_sha, plan_sha, report_sha, paste_sha)
        need(getattr(args, "visual_plan_override", None) or digest(args.plan.read_bytes()) == plan_sha,
             "验收期间计划已变化")
        return {**result, "status": "pass", "reviewed_cards": len(queue)}, 0
    except GateError as exc:
        return dict(status="block" if exc.code == 2 else "unverified", report=str(report), reason=str(exc)), exc.code


def card_width_arg(value):
    width = int(value)
    if not 320 <= width <= 900:
        raise argparse.ArgumentTypeError("卡面宽度须为 320–900 CSS px")
    return width


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check-plan").add_argument("plan", type=Path)
    capture = commands.add_parser("capture")
    verify = commands.add_parser("verify")
    for command in (capture, verify):
        command.add_argument("txt", type=Path)
        command.add_argument("--plan", type=Path, required=True)
        command.add_argument("--width", type=card_width_arg, metavar="320–900")
    capture.add_argument("--output", type=Path, required=True)
    capture.add_argument("--member", choices=("free", "pro"), required=True)
    capture.add_argument("--renderer")
    capture.add_argument("--offline", action="store_true")
    capture.add_argument("--media-manifest", type=Path)
    capture.add_argument("--jobs", type=int, choices=range(1, 5))
    refresh = capture.add_mutually_exclusive_group()
    refresh.add_argument("--recapture", type=int, action="append", metavar="N", help="指定卡号重截，可重复")
    refresh.add_argument("--recapture-all", action="store_true", help="本轮禁用截图复用")
    refresh.add_argument("--resume-report", type=Path, help="从同稿超时报告中恢复完整卡，补截缺失卡")
    verify.add_argument("--report", type=Path, required=True)
    verify.add_argument("--review", type=Path)
    try:
        from visual_progress import run_with_visual_progress
        result, code = run_with_visual_progress(parser.parse_args(), main)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.TimeoutExpired) as exc:
        code = exc.code if isinstance(exc, GateError) else 3
        result = dict(status="block" if code == 2 else "unverified", reason=str(exc))
    if result.get("status") in {"awaiting_visual_review", "pass"}:
        action = ("AI 继续逐卡实看，v2 每批最多 10 张，逐批提交 verify，未齐不交成品。" if code else
                  "继续按用途执行 deliver.py，把 final_message 发到聊天。仅通过 verify 不能交付或上传。")
        update = result.get("preview_update") or {}
        if update.get("warning") or update.get("scheduleError"):
            action = "向用户说明渲染器提醒：" + (update.get("warning") or update["scheduleError"]) + " " + action
        if update.get("schedule") == "ask":
            action += " 在聊天中询问一次，不阻塞本批：" + update["question"]
        result = {"next_action": action, **result}
    print(json.dumps(result, ensure_ascii=True))
    return code


if __name__ == "__main__":
    sys.exit(cli())
