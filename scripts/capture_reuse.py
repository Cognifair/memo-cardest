"""Choose screenshot inputs, never approve a review or edit a frozen plan."""
import json
from pathlib import Path

import review_ledger as ledger
from check_txt_visual import digest, evidence_queue, load, need, nonblank


def recover_report(path, root, txt, plan, width, refresh=()):
    """Recover intact cards from a timed-out all-card capture of the exact same input."""
    path = path.resolve()
    report, sha = load(path)
    shots = report["screenshots"]
    need(shots.get("cardWidth") == width and shots.get("runtime"), "补图须有同宽度的渲染环境记录")
    queue, checked, _, _ = evidence_queue(path, txt, plan, width, recover_incomplete=True)
    need(checked == sha and None in queue, "待补图报告已变更或未缺图")
    lines = txt.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    cards = []
    for row, item, evidence in zip(queue, report["inventory"], shots["evidence"], strict=True):
        if not row or row["card"] in refresh:
            cards.append(None)
            continue
        # Cache only the bytes. A partial report never becomes a complete index or a receipt.
        for name, expected in zip(row["screenshot_paths"], row["png_sha256"], strict=True):
            data = Path(name).read_bytes()
            need(digest(data) == expected, "恢复时截图已变化")
            ledger.store(root / "captures", data)
        body = "\n".join(lines[item["sourceLine"] - 1:item["sourceLastLine"]])
        cards.append(dict(content=digest(body.encode()), chapter=item["chapter"], evidence=evidence))
    return ledger.capture_set(root, report, sha, cards, "incomplete_report")


def api_preview(plan_path, plan, txt, width, refresh=(), *, for_review=False):
    """Join only the local preview of this bound API projection."""
    import api_batch_gate as gate

    home = plan_path.resolve().parent
    if not home.name.endswith(".g4") or plan_path.name != "prewrite-plan.json":
        return None
    batch = home.parent
    original = batch / "local-preview" / "local-preview-plan.json"
    project = batch if original.is_file() else batch.parent
    if project != batch:
        original = project / "visual-plan.json"
    route_file = project / "delivery-route.json"
    if not original.is_file() or not route_file.is_file():
        return None
    route, _ = load(route_file)
    if route.get("delivery") != "openapi":
        return None
    journal = batch / home.name[:-3]
    projection, frozen, _, _ = gate.prewrite_inputs(journal)
    need(frozen == plan_path.resolve() and load(frozen)[0] == plan and projection.read_bytes() == txt,
         "不是当前 API 绑定的写前稿")
    state, _ = load(journal)
    chapters, _ = load(batch / "chapters.json")
    preview, preview_sha = load(original)
    deck = chapters["deck_id"]
    need(nonblank(deck) and all(x["expected"]["deck_id"] == deck for x in state["items"]),
         "预览与 API 目标牌组不一致")
    if "target_deck" in route:
        need(route["target_deck"]["id"] == deck, "预览与 API 目标牌组不一致")
    else:
        # Historical same-batch layout stored only the name on the route. Require
        # the same task's confirmed chapter plan and independent create/readback
        # receipt to bind the names and IDs; don't generalize to a sibling batch.
        need(project == batch and nonblank(route.get("target_name"))
             and nonblank(preview.get("task_id")) and preview["task_id"] == state["task_id"], "缺同批预览目标牌组证据")
        chapter_plan, _ = load(batch / "chapter_plan.json")
        receipt, _ = load(batch / "chapters-receipt.json")
        planned = [c["name"] for c in chapter_plan["chapters"]]
        need(chapter_plan["task_id"] == state["task_id"] and receipt["schema"] == 1 and receipt["deck_id"] == deck
             and planned == receipt["planned_order"] == [c["name"] for c in chapters["chapters"]]
             and [(c["id"], c["name"]) for c in receipt["created"]] == [(c["id"], c["name"]) for c in chapters["chapters"]]
             and set(planned) <= set(receipt["post_create_order"]), "缺同批独立回读的章节映射")
    names = {c["id"]: c["name"] for c in chapters["chapters"]}
    need(len(names) == len(chapters["chapters"]) == len(set(names.values())), "预览章节映射有歧义")
    need(not preview.get("diagnostic_only"), "不能复用回读诊断")
    for field in ("review_task", "kind", "review_policy_sha256"):
        if field in preview and field in plan:
            need(preview[field] == plan[field], "预览与写前任务或口径不一致")
    if for_review:
        need(preview.get("kind") == plan.get("kind") and preview.get("review_task") == plan.get("review_task"),
             "预览与写前任务或验收要求不一致")
    old_root = ledger.root_for(original, preview)
    old = ledger.capture_candidates(old_root, preview, width, plan_sha=preview_sha, include_index=for_review)
    if old is None:
        return None

    # Older local plans omitted explicit keys. Recover them only from a one-to-one
    # manifest whose exact content agrees with the archived preview, never from order alone.
    specs = preview["cards"]
    manifest = None
    if any(not spec.get("key") for spec in specs):
        manifest = json.loads((project / "output" / "cards-local-preview.json").read_bytes())
        need(isinstance(manifest, list) and len(manifest) == len(specs), "预览缺唯一卡键映射")
    prior = {}
    for i, (spec, card) in enumerate(zip(specs, old["cards"], strict=True)):
        if not card:
            continue
        key = spec.get("key")
        if not key:
            meta = manifest[i]
            key = meta["key"]
            if (meta["chapter_name"] != spec["chapter"] or
                    digest(meta["content"].encode()) != card["content"]):
                continue
        need(key and key not in prior, "预览稳定键不唯一")
        prior[key] = (spec, card)

    cards = []
    for spec, item in zip(plan["cards"], state["items"], strict=True):
        key = spec["key"]
        need(item["key"] == key, "当前章序和 API 清单不匹配")
        match = None
        if key in prior and spec["card"] not in refresh:
            prev, candidate = prior[key]
            chapter = names.get(item["expected"]["chapter_id"])
            if (chapter and candidate["chapter"] == prev["chapter"] == chapter
                    and prev["front"] == spec["front"] and prev["back"] == spec["back"]
                    and digest(item["expected"]["content"].encode()) == candidate["content"]):
                # Only the non-rendered heading changes. Node independently compares
                # the actual body, environment, every image and every ordered PNG.
                match = candidate if for_review else dict(candidate, chapter=spec["chapter"])
        cards.append(match)
    if any(cards):
        return dict(old, cards=cards, source="api_preview")


def api_observations(plan_path, plan, txt, report, queue):
    """Resolve original observations only when the current official report proves equivalence."""
    try:
        shots = report["screenshots"]
        old = api_preview(plan_path, plan, txt, shots.get("cardWidth"), for_review=True)
        if not old or not old["runtime"] or old["runtime"] != shots.get("runtime"):
            return {}
        root = Path(old["directory"]).parent
        # Use the original chapter name only to check the old fingerprint. The new
        # fingerprint and whole-batch receipt still bind the actual API projection.
        env = ledger.renderer_fingerprint(report)
        version = ledger.fingerprint(ledger.policy())
        archived = {row["key"]: row for row in old["index_rows"]}
        matches = {}
        for spec, candidate, row in zip(plan["cards"], old["cards"], queue, strict=True):
            prior = archived.get(row["key"])
            if candidate and prior and ledger.same_evidence(prior, row):
                original = dict(spec, chapter=candidate["chapter"])
                if prior["fingerprint"] == ledger.card_fingerprint(original, row, "prewrite", version, env):
                    matches[row["key"]] = (root, old["index"], prior)
        return matches
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def select(args, plan, txt, refresh):
    root = ledger.root_for(args.plan, plan)
    resume = getattr(args, "resume_report", None)
    if resume:
        return recover_report(resume, root, txt, plan, args.width, refresh)
    local = ledger.capture_candidates(root, plan, args.width, refresh)
    if local and all(local["cards"]):
        return local
    # Only look in the requested output directory, never in sibling tasks.
    reports = args.output.glob("preview-*/report.json")
    for file in sorted(reports, key=lambda p: p.stat().st_mtime_ns, reverse=True):
        try:
            return recover_report(file, root, txt, plan, args.width, refresh)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    if local:
        return local
    try:
        return api_preview(args.plan, plan, txt, args.width, refresh)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        # No trustworthy bridge: require new screenshots, never infer a verdict.
        return None
