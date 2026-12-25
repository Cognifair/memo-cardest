"""Local evidence gates for v3 API body writes, before pilot and expansion."""
import argparse
from collections import defaultdict
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def save_new(path, value):
    with Path(path).open("x", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write("\n")


def gate_dir(journal):
    path = Path(journal).resolve()
    return path.parent / (path.name + ".g4")


def snapshots_path(journal):
    return gate_dir(journal) / "snapshots.json"


def original_kind(path):
    with path.open("rb") as f:
        header = f.read(8)
    ext = path.suffix.lower()
    if ext == ".doc" or header == bytes.fromhex("d0cf11e0a1b11ae1"):
        return "legacy_word"
    if ext in (".docx", ".docm", ".dotx", ".dotm") or header.startswith(b"PK\x03\x04"):
        with zipfile.ZipFile(path) as archive:
            is_word = "word/document.xml" in archive.namelist()
        need(is_word, "source_archive_must_be_unpacked_and_originals_declared")
        return "word"
    return "other"


def source_inventory(plan):
    sources = plan.get("sources")
    need(isinstance(sources, dict) and sources, "original_source_inventory_required")
    used = {card.get("source_id") for card in plan["cards"]}
    need(used == set(sources), "every_card_requires_original_source_id")
    results = {}
    for key, value in sources.items():
        path = Path(value)
        need(path.is_absolute() and path.is_file(), "original_source_path_required")
        results[key] = dict(path=str(path.resolve()), kind=original_kind(path), sha256=file_sha(path))
    return results


def body_items(state):
    return [i for i in state["items"] if i["operation"] in ("create", "update")]


def identity(state):
    # Status and GET verification may change; frozen scope and intended bytes may not.
    fields = ("key", "operation", "baseline", "expected", "source_material")
    value = [state["task_id"], state["account_alias"],
             [{k: i.get(k) for k in fields} for i in state["items"]]]
    return sha(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8"))


def check_source(source, item, manifests, repeated=(), converted=(), shared_ids=()):
    material = item.get("source_material")
    if source["kind"] == "other":
        need(material == "non_docx", "source_declaration_disagrees_with_original")
        return {}
    need(isinstance(material, dict) and isinstance(material.get("docx_manifest"), str),
         "word_origin_requires_docx_manifest_even_after_conversion")
    path = Path(material["docx_manifest"])
    need(path.is_absolute(), "word_manifest_must_be_absolute")
    doc = read(path)
    manifests[str(path.resolve())] = file_sha(path)
    if source["kind"] == "word":
        need(doc["docx_sha256"] == source["sha256"], "word_manifest_not_bound_to_original")
    else:
        need(doc.get("legacy_word_sha256") == source["sha256"],
             "legacy_word_requires_original_hash_and_reviewed_docx_conversion")
        comparison = doc["questions"][item["key"]].get("legacy_layout_review")
        need(isinstance(comparison, dict) and comparison.get("outcome") == "match" and
             isinstance(comparison.get("observation"), str) and comparison["observation"].strip(),
             "legacy_word_needs_question_layout_comparison")
        need(screenshot(path, comparison["original_png"]) != screenshot(path, comparison["converted_png"]),
             "legacy_word_requires_separate_original_and_converted_views")
    from docx_coverage import check
    return check(path, item["key"], item["expected"]["content"], repeated=repeated,
                 repeated_converted=converted, repeated_ids=shared_ids, preflight=True)


def media_inventory(sources):
    from docx_coverage import read_source
    volumes = defaultdict(set)
    small_by_source = {}
    for key, source in sources.items():
        if source["kind"] != "word":
            continue
        references = read_source(Path(source["path"]))[0]["references"]
        for row in references:
            if row["source_sha256"]:
                volumes[row["source_sha256"]].add(source["sha256"])
        small = sum(0 < (row["pixel_width"] or 0) < 200 for row in references)
        if small:
            small_by_source[key] = small
    return dict(cross_volume={h: len(v) for h, v in sorted(volumes.items()) if len(v) >= 5},
                small_by_source=small_by_source)


def converted_media_inventory(sources, cards, items):
    """Word embedded bytes can differ across volumes even when the converted image is identical."""
    from check_media_refs import PIC
    converted, ids, manifests = defaultdict(set), defaultdict(set), {}
    for card, item in zip(cards, items):
        if sources[card["source_id"]]["kind"] == "other":
            continue
        volume = sources[card["source_id"]]["sha256"]
        material = item.get("source_material")
        path = material.get("docx_manifest") if isinstance(material, dict) else None
        if not path:
            continue  # check_source will reject the missing source binding
        if path not in manifests:
            manifests[path] = read(path)
        files = manifests[path].get("files", {})
        for media_id in set(PIC.findall(item["expected"]["content"])):
            ids[media_id].add(volume)
            digest = files.get(media_id, {}).get("converted_sha256", "")
            if re.fullmatch("[0-9a-f]{64}", str(digest)):
                converted[digest].add(volume)
    return dict(converted_sha256={h: len(v) for h, v in sorted(converted.items()) if len(v) >= 5},
                media_id={i: len(v) for i, v in sorted(ids.items()) if len(v) >= 5})


def check_media_decisions(card, body, footprint, decisions):
    from check_media_refs import PIC
    def text(value):
        return isinstance(value, str) and bool(value.strip())

    source_id = card["source_id"]
    row = decisions.get(source_id, {})
    need(isinstance(row, dict), "invalid_media_decisions")
    images = footprint.get("images") or PIC.search(body) or card.get("source_has_figures") is True
    tables = card.get("source_has_tables") is True or bool(re.search(r"\\begin\{(?:array|tabular)\}", body))
    if footprint.get("word_table"):
        kind = row.get("word_table_kind")
        need(kind in ("data", "layout_only") and text(row.get("word_table_evidence")),
             "word_table_requires_source_classification")
        tables = tables or kind == "data"
    if images:
        need(row.get("image_mode") in ("original", "upscale", "redraw", "mixed", "omit") and
             text(row.get("image_user_evidence")) and
             (row["image_mode"] != "mixed" or text(row.get("image_scope"))) and
             (row["image_mode"] != "omit" or not PIC.search(body)),
             "image_mode_requires_user_confirmation")
    if tables:
        need(text(row.get("table_style")) and text(row.get("table_user_evidence")),
             "table_style_requires_user_confirmation")


def freeze(plan_path, output):
    from check_api_visual import plan_cards
    plan = read(plan_path)
    plan_cards(plan)
    route = Path(plan_path).with_name("delivery-route.json")
    if route.is_file():
        from check_txt_visual import verify_examples
        verify_examples(plan, read(route))
    sources = source_inventory(plan)
    if "content_coverage" in plan:
        from content_gate import inventory
        inventory(plan, sources)
    from review_ledger import fingerprint, policy
    save_new(output, dict(schema=1, plan_sha256=file_sha(plan_path), sources=sources,
                          review_policy_sha256=fingerprint(policy()),
                          media_review=media_inventory(sources)))


def pilot_indices(cards, items, sources):
    # Small, deterministic set: first card plus first example of each risk.
    cover = set()
    selected = []
    for n, (card, item) in enumerate(zip(cards, items)):
        body = item["expected"]["content"]
        risk = {tag for tag, token in (("choice", "[Choice#"), ("pic", "[Pic#"),
                                        ("math", "[E#"), ("cloze", "[F#")) if token in body}
        source = sources[card["source_id"]]["kind"]
        if source != "other":
            risk.add(source)
        if len(body) >= 1800:
            risk.add("long")
        if n == 0 or risk - cover:
            selected.append(n)
        cover.update(risk)
    return selected


def frozen_plan(plan_path, frozen):
    from check_api_visual import plan_cards
    plan = read(plan_path)
    cards, keys = plan_cards(plan)
    basis = read(frozen)
    need(basis["schema"] == 1 and basis["plan_sha256"] == file_sha(plan_path),
         "frozen_source_plan_changed")
    if "review_policy_sha256" in basis:
        from review_ledger import fingerprint, policy
        need(basis["review_policy_sha256"] == fingerprint(policy()), "review_policy_changed_refreeze_required")
    sources = source_inventory(plan)
    need(sources == basis["sources"], "original_source_changed")
    return plan, cards, keys, basis, sources


def requires_content_review(state):
    return any(item["operation"] == "update" for item in state["items"])


def content_review_path(journal):
    return Path(journal).resolve().with_name("content-review.json")


def check_content_review(state, plan, plan_path, frozen, basis, sources, receipt):
    if not requires_content_review(state):
        return None
    from content_gate import review
    need("content_coverage" in plan, "content_gate_source_inventory_required")
    need(receipt is not None and receipt.is_file(), "content_gate_receipt_required")
    raw = receipt.read_bytes()
    review(state, plan, basis, sources, json.loads(raw.decode("utf-8-sig")))
    return dict(receipt_sha256=sha(raw), plan=str(Path(plan_path).resolve()),
                plan_sha256=basis["plan_sha256"], frozen=str(Path(frozen).resolve()),
                frozen_sha256=file_sha(frozen), sources=sources)


def stage_inputs(state, plan_path, frozen, receipt=None):
    from check_txt_visual import expected_body, verify_examples
    items = body_items(state)
    plan, cards, keys, basis, sources = frozen_plan(plan_path, frozen)
    need(keys == [i["key"] for i in items] and all(i["status"] == "planned" for i in items),
         "g4_stage_requires_full_original_unwritten_scope")
    need(len({i["expected"]["deck_id"] for i in items}) == 1, "g4_requires_one_target_deck_per_batch")
    examples = verify_examples(plan)
    content = check_content_review(state, plan, plan_path, frozen, basis, sources, receipt)
    manifests = {}
    decisions = plan.get("media_decisions", {})
    need(isinstance(decisions, dict) and set(decisions) <= set(sources), "invalid_media_decisions")
    repeated = set(media_inventory(sources)["cross_volume"])
    converted = converted_media_inventory(sources, cards, items)
    for card, item in zip(cards, items):
        footprint = check_source(sources[card["source_id"]], item, manifests, repeated,
                                 converted["converted_sha256"], converted["media_id"])
        expected = item["expected"]
        check_media_decisions(card, expected["content"], footprint, decisions)
        need(expected["grammar_version"] == 3, "g4_requires_v3")
        need(not any(c in expected["chapter_id"] for c in "\r\n"), "invalid_visual_target_chapter")
        lines = expected["content"].replace("\r\n", "\n").replace("\r", "\n").strip().split("\n")
        need(lines and not any(re.fullmatch(r"[ \t]*===[ \t]*", x) or x.lstrip().startswith("###")
                               for x in lines), "card_conflicts_with_visual_txt_container")
        expected_body(lines, card, dict(sourceLine=1, sourceLastLine=len(lines)), examples)
    chosen = pilot_indices(cards, items, sources)
    return cards, keys, basis, items, chosen, manifests, converted, content


def stage(journal, plan_path, frozen):
    from check_api_visual import CHAPTER
    import change_journal as cj
    root = gate_dir(journal)
    state = cj.validate_journal(read(journal))
    cards, keys, basis, items, chosen, manifests, converted, content = stage_inputs(
        state, plan_path, frozen, content_review_path(journal))
    plan = read(plan_path)
    need(file_sha(plan_path) == basis["plan_sha256"], "frozen_source_plan_changed")
    root.mkdir(exist_ok=False)
    with (root / "pilot.txt").open("x", encoding="utf-8", newline="\n") as f:
        f.write(f"牌组名称：API 写前试卡\n牌组简介：仅供本地取证\n### {CHAPTER}\n")
        for index in chosen:
            f.write(items[index]["expected"]["content"].strip() + "\n===\n")
    save_new(root / "pilot-plan.json", dict(schema=1, cards=[
        dict(cards[i], card=n) for n, i in enumerate(chosen, 1)]))
    prewrite_txt, prewrite_plan = root / "prewrite.txt", root / "prewrite-plan.json"
    sections = defaultdict(int)
    last_chapter = None
    projected_cards = []
    with prewrite_txt.open("x", encoding="utf-8", newline="\n") as f:
        f.write("牌组名称：API 全批待写稿\n牌组简介：仅供写前本地验收，不是导入文件\n")
        for card, item in zip(cards, items):
            target = item["expected"]
            if target["chapter_id"] != last_chapter:
                last_chapter = target["chapter_id"]
                sections[last_chapter] += 1
                chapter = f"API 目标章 {last_chapter} · {sections[last_chapter]}"
                f.write(f"### {chapter}\n")
            projected_cards.append(dict(card, chapter=chapter))
            f.write(target["content"].replace("\r\n", "\n").replace("\r", "\n") + "\n===\n")
    revision = {}
    options = {}
    if "review_policy_sha256" in basis:
        revision = dict(review_policy_sha256=basis["review_policy_sha256"])
        options = {k: plan[k] for k in ("kind", "reviews_dir", "review_task", "word_examples") if k in plan}
        options.update(sources=plan["sources"], source_hashes={k: v["sha256"] for k, v in basis["sources"].items()})
    save_new(prewrite_plan, dict(schema=1, cards=projected_cards, **options, **revision))
    save_new(root / "binding.json", dict(schema=1, identity=identity(state), **revision,
        full_plan_sha256=basis["plan_sha256"], pilot_keys=[keys[i] for i in chosen],
        manifests=manifests, converted_media_review=converted, pilot_txt_sha256=file_sha(root / "pilot.txt"),
        pilot_plan_sha256=file_sha(root / "pilot-plan.json"),
        prewrite=dict(txt_sha256=file_sha(prewrite_txt), plan_sha256=file_sha(prewrite_plan),
                      original_plan=str(Path(plan_path).resolve()), frozen=str(Path(frozen).resolve()),
                      frozen_sha256=file_sha(frozen), sources=basis["sources"], cards=len(cards)),
        **({"content_review": content} if content is not None else {})))
    return root


def paths(journal, state, key):
    items = [i for i in state["items"] if i["key"] == key]
    if not items or items[0]["operation"] == "move":
        return None
    root = gate_dir(journal)
    need((root / "binding.json").is_file(), "g4_write_binding_required")
    binding = read(root / "binding.json")
    need(binding["schema"] == 1 and identity(state) == binding["identity"], "g4_bound_scope_changed")
    return root, binding


def approve_local(journal, report, review, width=None):
    from check_txt_visual import evidence_queue, verify_review
    root = gate_dir(journal)
    binding = read(root / "binding.json")
    txt, plan = root / "pilot.txt", root / "pilot-plan.json"
    need(file_sha(txt) == binding["pilot_txt_sha256"] and file_sha(plan) == binding["pilot_plan_sha256"],
         "g4_pilot_input_changed")
    queue, report_sha, _, paste_sha = evidence_queue(Path(report).resolve(), txt.read_bytes(), read(plan), width)
    verify_review(Path(review).resolve(), queue, file_sha(txt), file_sha(plan), report_sha, paste_sha)
    save_new(root / "local.json", dict(binding_sha256=file_sha(root / "binding.json"),
        report_sha256=report_sha, review_sha256=file_sha(review)))


def check_bound_material(item, binding):
    material = item["source_material"]
    if isinstance(material, dict):
        doc = Path(material["docx_manifest"]).resolve()
        need(binding["manifests"].get(str(doc)) == file_sha(doc), "g4_word_manifest_changed")


def prewrite_inputs(journal, state=None, binding=None):
    if state is None:
        import change_journal as cj
        state = cj.validate_journal(read(journal))
    root = gate_dir(journal)
    path = root / "binding.json"
    raw = path.read_bytes()
    current = json.loads(raw.decode("utf-8-sig"))
    need((binding is None or binding == current) and current["identity"] == identity(state),
         "g4_bound_scope_changed")
    basis = current.get("prewrite")
    need(isinstance(basis, dict), "g4_prewrite_binding_required")
    txt, plan = root / "prewrite.txt", root / "prewrite-plan.json"
    checks = ((txt, basis["txt_sha256"]), (plan, basis["plan_sha256"]),
              (Path(basis["original_plan"]), current["full_plan_sha256"]),
              (Path(basis["frozen"]), basis["frozen_sha256"]))
    need(all(file.is_file() and file_sha(file) == expected for file, expected in checks),
         "g4_prewrite_inputs_missing_or_changed")
    check_sources(basis["sources"], reason="g4_prewrite_source")
    return txt, plan, sha(raw), basis["cards"]


def current_prewrite(journal, inputs):
    from deliver import current, scope_sha256
    txt, _, binding_sha, cards = inputs
    receipt = gate_dir(journal) / "api-prewrite-handoff.json"
    try:
        row = read(receipt)
        home = gate_dir(journal)
        binding = read(home / "binding.json")
        if "review_policy_sha256" in binding:
            from readback_gate import prewrite
            prewrite(home, binding)
        if (row["purpose"] == "api-prewrite" and row["reviewed_cards"] == cards
                and row["bindings"] == {"binding_sha256": binding_sha}):
            return current(receipt, file_sha(txt), row["proof_sha256"], scope=scope_sha256(row))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def untracked_creates(journal, state):
    """An independent create log is a reason to reconcile, never proof of a successful GET."""
    receipts = Path(journal).with_name("created-receipts.json")
    if not receipts.is_file():
        return []
    actual = read(receipts)
    need(isinstance(actual, dict), "invalid_external_creation_receipts")
    return [item["key"] for item in state["items"]
            if item["operation"] == "create" and item["status"] == "planned"
            and item["key"] in actual]


def authorize(journal, state, key, *, writing=True):
    entry = paths(journal, state, key)
    if entry is None:
        return
    root, binding = entry
    check_content_binding(journal, state, binding)
    item = next(i for i in state["items"] if i["key"] == key)
    check_bound_material(item, binding)
    if "review_policy_sha256" not in binding:
        need((root / "local.json").is_file(), "g4_local_pilot_review_required")
        need(read(root / "local.json")["binding_sha256"] == file_sha(root / "binding.json"),
             "g4_local_pilot_binding_changed")
    if writing:
        need(not untracked_creates(journal, state), "g4_external_creates_require_readback")
        inputs = prewrite_inputs(journal, state, binding)
        need(current_prewrite(journal, inputs), "g4_prewrite_creator_handoff_required")
    if key not in binding["pilot_keys"]:
        need(expansion_mode(journal, state, binding), "g4_postwrite_pilot_required_before_expansion")


@lru_cache(maxsize=128)
def source_digest(path, stat_signature):
    return file_sha(path)


def check_content_binding(journal, state, binding):
    if not requires_content_review(state):
        return
    check = binding.get("content_review")
    need(isinstance(check, dict), "content_gate_write_binding_required")
    files = ((content_review_path(journal), "receipt_sha256"),
             (Path(check["plan"]), "plan_sha256"), (Path(check["frozen"]), "frozen_sha256"))
    need(all(path.is_file() and file_sha(path) == check.get(field) for path, field in files),
         "content_gate_bound_evidence_missing_or_changed")
    sources = check.get("sources")
    need(isinstance(sources, dict) and sources, "content_gate_bound_sources_missing")
    check_sources(sources, reason="content_gate_bound_source")


def check_sources(sources, *, reason):
    for source in sources.values():
        path = Path(source["path"])
        need(path.is_file(), reason + "_missing")
        stat = path.stat()
        signature = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        need(source_digest(path, signature) == source["sha256"], reason + "_changed")


def eligible_keys(journal, state):
    if state["items"][0]["operation"] == "copy":
        import copy_batch
        return set(copy_batch.eligible(journal, state))
    body = body_items(state)
    if not body:
        return {i["key"] for i in state["items"]}
    root, binding = paths(journal, state, body[0]["key"])
    authorize(journal, state, binding["pilot_keys"][0])
    if expansion_mode(journal, state, binding):
        return {i["key"] for i in state["items"]}
    return set(binding["pilot_keys"])


def expansion_basis(journal, state, binding):
    from check_api_visual import checked_snapshot
    body = body_items(state)
    keys = binding["pilot_keys"]
    items = {item["key"]: item for item in body}
    need(isinstance(keys, list) and keys and set(keys) <= items.keys()
         and keys == [item["key"] for item in body if item["key"] in keys], "invalid_g4_pilot_keys")
    data = read(snapshots_path(journal))
    actual = data.get("cards")
    need(set(data) == {"schema", "cards"} and data["schema"] == 1
         and isinstance(actual, dict) and set(keys) <= actual.keys() <= items.keys(),
         "pilot_needs_exact_staged_independent_get")
    evidence = []
    for n, key in enumerate(keys, 1):
        item = items[key]
        observed, _ = checked_snapshot(item, actual[key], n)
        writes = [row for row in item["history"] if row["state"] in ("written", "uncertain")]
        need(writes, "pilot_needs_recorded_write")
        evidence.append([key, observed, writes])
    # Unrelated writes and identical fresh GETs do not invalidate pilot evidence.
    return dict(api_binding_sha256=file_sha(gate_dir(journal) / "binding.json"),
                api_pilot_get_sha256=sha(json.dumps(evidence, ensure_ascii=False, sort_keys=True).encode("utf-8")))


def expansion_capture_inputs(journals, snapshots, plan_path, plan, plan_sha):
    import change_journal as cj
    from check_api_visual import plan_cards, prepare
    need(len(journals) == 1 and snapshots.resolve() == snapshots_path(journals[0]),
         "pilot_requires_original_journal_and_its_get_snapshots")
    ledger = journals[0]
    state = cj.validate_journal(read(ledger))
    cards, keys = plan_cards(plan)
    _, binding = paths(ledger, state, keys[0])
    need(binding["full_plan_sha256"] == plan_sha == file_sha(plan_path), "g4_bound_plan_changed")
    authorize(ledger, state, binding["pilot_keys"][0], writing=False)
    basis = expansion_basis(ledger, state, binding)
    rendered, _, mapping = prepare(plan, journals, snapshots, selected=set(binding["pilot_keys"]))
    need([row["key"] for row in mapping] == binding["pilot_keys"], "pilot_scope_mismatch")
    need(basis == expansion_basis(ledger, cj.validate_journal(read(ledger)), binding),
         "pilot_evidence_changed_during_read")
    scope = dict(schema=1, purpose="expansion_pilot", full_plan_sha256=plan_sha,
                 cards=[dict(cards[row["original_card"] - 1], card=row["card"]) for row in mapping])
    return rendered, basis, mapping, scope, sha(json.dumps(scope, ensure_ascii=False, sort_keys=True).encode("utf-8"))


def preview_queue(journal, plan, txt, report, width):
    from check_txt_visual import evidence_queue, load
    doc, plan_sha = load(plan)
    rendered, basis, mapping, scope, scope_sha = expansion_capture_inputs(
        [journal], snapshots_path(journal), plan, doc, plan_sha)
    report = report.resolve()
    need(txt.read_bytes() == rendered, "pilot_readback_txt_changed")
    hashes = dict(txt_sha256=sha(rendered), report_sha256=file_sha(report))
    capture = read(txt.parent / "api-capture-basis.json")
    need(capture == dict(schema=1, scope="expansion_pilot", plan_sha256=plan_sha,
                         report=str(report), **hashes, **basis), "pilot_capture_not_bound_to_current_get")
    queue, report_sha, _, paste_sha = evidence_queue(report, rendered, scope, width)
    need(report_sha == hashes["report_sha256"], "pilot_report_changed_during_review")
    return queue, hashes, scope_sha, paste_sha, basis, mapping


def approve_preview(journal, plan, txt, report, review, width=375):
    from check_txt_visual import verify_review
    import change_journal as cj
    queue, hashes, scope_sha, paste_sha, basis, mapping = preview_queue(journal, plan, txt, report, width)
    proof = read(review)
    need(all(proof.get(k) == v for k, v in basis.items()), "pilot_review_not_bound_to_current_get")
    review_sha = file_sha(review)
    verify_review(review.resolve(), queue, hashes["txt_sha256"], scope_sha, hashes["report_sha256"], paste_sha)
    root = gate_dir(journal)
    with cj.locked(journal):
        state = cj.validate_journal(read(journal))
        _, binding = paths(journal, state, mapping[0]["key"])
        need(basis == expansion_basis(journal, state, binding)
             and hashes["report_sha256"] == file_sha(report) and review_sha == file_sha(review),
             "pilot_evidence_changed_during_review")
        save_new(root / "preview.json", dict(schema=1, mode="preview", **basis, **hashes,
            report=str(report.resolve()), review=str(review.resolve()), review_sha256=review_sha,
            reviewed_keys=[row["key"] for row in mapping], client_preview="not_checked"))


def expansion_mode(journal, state, binding):
    root = gate_dir(journal)
    if (root / "client.json").is_file():
        need(read(root / "client.json")["binding_sha256"] == file_sha(root / "binding.json"),
             "g4_real_client_pilot_binding_changed")
        return "client"
    if "review_policy_sha256" in binding:
        if not (root / "readback-pilot.json").is_file():
            return None
        from readback_gate import validate
        proof = read(root / "readback-pilot.json")
        doc = validate(proof["readback_receipt"], root, binding, True)
        basis = expansion_basis(journal, state, binding)
        from review_ledger import fingerprint
        cards = read(snapshots_path(journal))["cards"]
        need(all(proof.get(k) == v for k, v in basis.items()) and
             doc["scope_sha256"] == fingerprint([[k, cards[k], "verified"] for k in binding["pilot_keys"]]),
             "g4_expansion_readback_stale")
        return "readback"
    if (root / "preview.json").is_file():
        proof = read(root / "preview.json")
        basis = expansion_basis(journal, state, binding)
        need(proof.get("schema") == 1 and proof.get("mode") == "preview"
             and proof.get("client_preview") == "not_checked" and proof.get("reviewed_keys") == binding["pilot_keys"]
             and all(proof.get(k) == v for k, v in basis.items())
             and proof["report_sha256"] == file_sha(proof["report"])
             and proof["review_sha256"] == file_sha(proof["review"]),
             "g4_expansion_preview_receipt_stale_or_invalid")
        return "preview"
    return None


def check_client_receipt(journal, receipt):
    import change_journal as cj
    from check_api_visual import timepoint
    root = gate_dir(journal)
    state = cj.validate_journal(read(journal))
    binding = read(root / "binding.json")
    items = {i["key"]: i for i in body_items(state)}
    first = binding["pilot_keys"][0]
    authorize(journal, state, first, writing=False)
    proof = read(receipt)
    need(proof["surface"] in ("markji_web_signed_in", "markji_mobile", "markji_desktop"),
         "real_client_surface_required")
    need(proof.get("schema") == 1 and isinstance(proof.get("reviewer"), str) and proof["reviewer"].strip(),
         "client_receipt_reviewer_required")
    need(isinstance(proof["deck_list"], dict) and proof["deck_list"]["verdict"] == "pass",
         "client_deck_list_not_passed")
    ids = {items[k]["expected"]["deck_id"] for k in items}
    need(ids == {proof["deck_list"]["deck_id"]}, "client_deck_identity_mismatch")
    actual = read(snapshots_path(journal))["cards"]
    cards = proof["cards"]
    need(isinstance(cards, list) and [c["key"] for c in cards] == binding["pilot_keys"],
         "real_client_pilot_scope_mismatch")
    newest = None
    for row in cards:
        item = items[row["key"]]
        observed = cj.snapshot(actual[row["key"]])
        expected = dict(item["expected"], card_id=item["bound_card_id"])
        need(item["status"] == "verified" and observed == expected and
             item["verification"]["observed"]["content_sha256"] == sha(observed["content"].encode("utf-8")),
             "pilot_needs_current_independent_get")
        need(row["verdict"] == "pass" and row["card_id"] == observed["card_id"] and
             row["chapter_id"] == observed["chapter_id"],
             "real_client_card_identity_or_verdict_invalid")
        checked = timepoint(item["verification"]["checked_at"])
        newest = checked if newest is None else max(newest, checked)
        client_evidence(receipt, row, checked)
    client_evidence(receipt, proof["deck_list"], newest)


def approve_client(journal, receipt):
    root = gate_dir(journal)
    check_client_receipt(journal, receipt)
    save_new(root / "client.json", dict(binding_sha256=file_sha(root / "binding.json"),
                                        receipt_sha256=file_sha(receipt)))


def screenshot(receipt, row):
    file = Path(receipt).resolve().parent / row["png"]
    digest = file_sha(file)
    need(digest == row["png_sha256"], "visual_evidence_hash_mismatch")
    with file.open("rb") as f:
        header = f.read(24)
    need(len(header) == 24 and header.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
         and int.from_bytes(header[16:20], "big") > 0 and int.from_bytes(header[20:24], "big") > 0,
         "client_evidence_requires_png")
    return digest


def client_evidence(receipt, row, after):
    from check_api_visual import timepoint
    need(timepoint(row["checked_at"]) >= after and isinstance(row["observation"], str)
         and row["observation"].strip(), "client_observation_or_screenshot_invalid")
    screenshot(receipt, row)


def retain_delivery(journals, snapshots, result):
    root = gate_dir(journals[0])
    if not (root / "binding.json").is_file():
        return False  # retrospective review is not a new guarded delivery
    binding = read(root / "binding.json")
    need(binding["full_plan_sha256"] == result["plan_sha256"], "g4_delivery_plan_not_frozen")
    import change_journal as cj
    state = cj.validate_journal(read(journals[0]))
    _, binding = paths(journals[0], state, binding["pilot_keys"][0])
    mode = expansion_mode(journals[0], state, binding)
    need(mode, "g4_delivery_requires_postwrite_pilot")
    extra = {}
    if "review_policy_sha256" in binding:
        from readback_gate import validate
        need("readback_receipt" in result, "use_reconcile_for_v2_delivery")
        proof = validate(result["readback_receipt"], root, binding, False)
        need(proof["journal_hashes"] == [file_sha(j) for j in journals]
             and proof["snapshots_sha256"] == file_sha(snapshots), "stale_readback_proof")
        extra = {k: result[k] for k in ("readback_receipt", "matched", "postwrite_visual_cards")}
    result.update(expansion_review=mode, pilot_client_preview="checked" if mode == "client" else "not_checked")
    record = dict(journals=[str(Path(j).resolve()) for j in journals],
                  journal_hashes=[file_sha(j) for j in journals],
                  snapshots=str(Path(snapshots).resolve()), snapshots_sha256=file_sha(snapshots),
                  report=result["report"], report_sha256=result["report_sha256"],
                  binding_sha256=file_sha(root / "binding.json"), expansion_review=mode, **extra,
                  **({k: result[k] for k in ("evidence_txt", "txt_sha256", "reviewed_cards")}
                     if "evidence_txt" in result else {}))
    from change_journal import save, locked
    for j in journals:
        file = gate_dir(j) / "delivery.json"
        if file.parent.is_dir():
            with locked(file):
                save(file, record)
    return True


def delivery_current(journal):
    root = gate_dir(journal)
    try:
        record = read(root / "delivery.json")
        originals = record["journals"]
        binding = read(gate_dir(originals[0]) / "binding.json")
        if "review_policy_sha256" in binding:
            from readback_gate import validate
            proof = validate(record["readback_receipt"], gate_dir(originals[0]), binding, False)
            if (record["journal_hashes"] != proof["journal_hashes"]
                    or record["snapshots_sha256"] != proof["snapshots_sha256"]
                    or file_sha(record["evidence_txt"]) != record["txt_sha256"]):
                return False
        if record.get("expansion_review") in ("preview", "readback"):
            import change_journal as cj
            original = originals[0]
            state = cj.validate_journal(read(original))
            binding = read(gate_dir(original) / "binding.json")
            if not expansion_mode(original, state, binding):
                return False
        return (str(Path(journal).resolve()) in originals and
                record["binding_sha256"] == file_sha(gate_dir(originals[0]) / "binding.json") and
                record["journal_hashes"] == [file_sha(p) for p in originals] and
                record["snapshots_sha256"] == file_sha(record["snapshots"]) and
                record["report_sha256"] == file_sha(record["report"]))
    except (OSError, KeyError, TypeError, ValueError, IndexError):
        return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action, fields in (("freeze", ("plan", "out")), ("stage", ("journal", "plan", "frozen")),
                           ("content-evidence", ("journal", "plan", "frozen")),
                           ("media-review", ("journal", "plan")),
                           ("approve-local", ("journal", "report", "review")),
                           ("approve-client", ("journal", "receipt")),
                           ("approve-preview", ("journal", "plan", "txt", "report", "review"))):
        sub = commands.add_parser(action)
        for field in fields:
            sub.add_argument("--" + field, type=Path, required=True)
        if action == "approve-preview":
            from check_txt_visual import card_width_arg
            sub.add_argument("--width", type=card_width_arg, default=375)
    try:
        args = parser.parse_args(argv)
        result = {"status": "pass", "action": args.action}
        if args.action == "freeze":
            freeze(args.plan, args.out)
        elif args.action == "stage":
            result["pilot_dir"] = str(stage(args.journal, args.plan, args.frozen))
        elif args.action == "content-evidence":
            import change_journal as cj
            from content_gate import binding_basis, inventory
            plan, _, _, basis, sources = frozen_plan(args.plan, args.frozen)
            state = cj.validate_journal(read(args.journal))
            units, requirements = inventory(plan, sources)
            result.update(status="review_required", **binding_basis(state, basis["plan_sha256"]),
                          source_units=list(units), requirements=list(requirements))
        elif args.action == "media-review":
            import change_journal as cj
            from check_api_visual import plan_cards
            plan = read(args.plan)
            cards, keys = plan_cards(plan)
            items = body_items(cj.validate_journal(read(args.journal)))
            need(keys == [item["key"] for item in items], "media_review_scope_mismatch")
            sources = source_inventory(plan)
            result.update(media_inventory(sources), converted=converted_media_inventory(sources, cards, items))
            result["status"] = "review_signals_only"
        elif args.action == "approve-local":
            approve_local(args.journal, args.report, args.review)
        elif args.action == "approve-preview":
            approve_preview(args.journal, args.plan, args.txt, args.report, args.review, args.width)
            result.update(expansion_review="preview", client_preview="not_checked", guarded_delivery=False)
        else:
            approve_client(args.journal, args.receipt)
        print(json.dumps(result, ensure_ascii=True))
        return 0
    except (OSError, ValueError, TypeError, KeyError, zipfile.BadZipFile) as exc:
        print(json.dumps(dict(status="block", reason=str(exc)), ensure_ascii=True))
        return 2


if __name__ == "__main__":
    sys.exit(main())
