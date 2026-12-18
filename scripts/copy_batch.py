"""Same-deck exact copies. All network I/O belongs to caller-supplied readers."""
import re
from pathlib import Path

import api_batch_gate as gate
import change_journal as cj
from change_journal import require
import write_guard


def media_refs(content):
    return re.findall(r"\[(?:Pic|Audio|Sound|Voice)#[^\]]+\]", content, re.I)


def unpack(value):
    """Adapter supplies one byte digest per occurrence, in content order."""
    cj.keys(value, cj.FIELDS, ("media_sha256",))
    card = cj.snapshot({k: value[k] for k in cj.FIELDS})
    hashes = value.get("media_sha256", [])
    refs = media_refs(card["content"])
    require(isinstance(hashes, list) and len(refs) == len(hashes)
            and all(isinstance(h, str) and re.fullmatch("[a-f0-9]{64}", h) for h in hashes),
            "copy_requires_media_byte_hashes")
    return card, hashes


def validate_entry(entry, source, target, seen):
    require(source["card_id"] not in seen, "duplicate_copy_source")
    seen.add(source["card_id"])
    require(source["chapter_id"] != target["chapter_id"] and source["content"].strip()
            and source["grammar_version"] == 3
            and target == dict(source, card_id=None, chapter_id=target["chapter_id"]),
            "copy_changed_or_unsupported_requires_g4")
    material = entry.get("source_material")
    cj.keys(material, ("media_sha256",))
    unpack({**source, **material})


def validate_results(state):
    used = {i["baseline"]["card_id"] for i in state["items"]}
    for i in state["items"]:
        cid = i["bound_card_id"]
        if cid is not None:
            require(cid not in used, "copy_requires_new_unique_id")
            used.add(cid)
        if i["status"] == "verified":
            expected = dict(i["expected"], card_id=cid)
            v = i["verification"]
            require(v["observed"] == observed(expected)
                    and v.get("media_sha256") == i["source_material"]["media_sha256"]
                    and any(e["state"] == "written" for e in i["history"]),
                    "copy_readback_evidence_changed")


def observed(card):
    content = card["content"]
    return {**{k: card[k] for k in cj.FIELDS if k != "content"},
            "content_length": len(content), "content_sha256": gate.sha(content.encode())}


def freeze(path, *, task_id, account_alias, deck_id, chapter_id, chapter_name,
           selection, fetch_source, preserve_order=True):
    """selection is an ordered iterable of (key, source_chapter_id, source_card_id)."""
    path = Path(path)
    require(type(preserve_order) is bool, "invalid_order_policy")
    cj.identifier(chapter_name)
    items = []
    for key, chapter, cid in selection:
        source, hashes = unpack(fetch_source(deck_id, cid))
        require((source["deck_id"], source["chapter_id"], source["card_id"]) ==
                (deck_id, chapter, cid), "copy_source_outside_scope")
        items.append(dict(key=key, operation="copy", baseline=source,
                          expected=dict(source, card_id=None, chapter_id=chapter_id),
                          source_material={"media_sha256": hashes}))
    plan = dict(task_id=task_id, account_alias=account_alias, items=items)
    require(not path.with_name("copy-scope.json").exists(), "copy_scope_exists")
    state = cj.mutate(path, "init", plan=plan)
    scope = dict(identity=gate.identity(state), deck_id=deck_id, chapter_id=chapter_id,
                 chapter_name=chapter_name, count=len(items), preserve_order=preserve_order)
    gate.save_new(path.with_name("copy-scope.json"), scope)
    return scope


def scope_for(path, state):
    scope = cj.read_json(path.with_name("copy-scope.json"))
    target = state["items"][0]["expected"]
    require(scope["identity"] == gate.identity(state)
            and scope["count"] == len(state["items"])
            and scope["deck_id"] == target["deck_id"] and scope["chapter_id"] == target["chapter_id"]
            and type(scope["preserve_order"]) is bool, "copy_frozen_scope_changed")
    cj.identifier(scope["chapter_name"])
    return scope


def check_chapter(scope, chapter, ids):
    require(all(chapter[k] == scope[k] for k in ("deck_id", "chapter_id", "chapter_name")),
            "copy_wrong_destination")
    actual = chapter["card_ids"]
    require(isinstance(actual, list) and chapter["count"] == len(actual)
            and sorted(actual) == sorted(ids), "copy_chapter_membership_mismatch")
    require(not scope["preserve_order"] or actual == ids, "copy_chapter_order_mismatch")
    return chapter


def approve(path, confirmed_scope, *, write_authorized, fetch_chapter):
    path = Path(path)
    state = cj.validate_journal(cj.read_json(path))
    scope = scope_for(path, state)
    require(write_authorized is True and scope == confirmed_scope
            and all(i["status"] == "planned" for i in state["items"]), "copy_confirmation_required")
    check_chapter(scope, fetch_chapter(scope["deck_id"], scope["chapter_id"]), [])
    gate.save_new(path.with_name("copy-approval.json"), {"scope": scope, "authorized_at": cj.now()})


def approved(path, state):
    scope = scope_for(path, state)
    approval = cj.read_json(path.with_name("copy-approval.json"))
    require(approval["scope"] == scope and approval["authorized_at"], "copy_confirmation_required")
    return scope


def eligible(path, state):
    scope = approved(Path(path), state)
    try:
        write_guard.require_running(scope["deck_id"])
    except write_guard.WriteStopped as exc:
        raise cj.JournalError(str(exc)) from exc
    if any(i["status"] not in ("planned", "verified") for i in state["items"]):
        return []
    return [i["key"] for i in state["items"] if i["status"] == "planned"][:1]


def before_write(path, state, key, fetch_source):
    require(eligible(path, state) == [key], "copy_previous_readback_required")
    item = next(i for i in state["items"] if i["key"] == key)
    source = item["baseline"]
    try:
        current, hashes = unpack(fetch_source(source["deck_id"], source["card_id"]))
    except Exception:
        raise cj.JournalError("copy_fresh_source_get_required") from None
    require(current == source and hashes == item["source_material"]["media_sha256"],
            "copy_source_changed_stop_and_review")


def audit_rows(state):
    return [dict(order=n, key=i["key"], source=observed(i["baseline"]),
                 source_media=[list(pair) for pair in zip(media_refs(i["baseline"]["content"]),
                                       i["source_material"]["media_sha256"])],
                 target_chapter_id=i["expected"]["chapter_id"], copy_card_id=i["bound_card_id"],
                 status=i["status"], readback=i["verification"])
            for n, i in enumerate(state["items"], 1)]


def audit(path, fetch_chapter):
    path = Path(path)
    with cj.locked(path):
        state = cj.validate_journal(cj.read_json(path))
        scope = approved(path, state)
        require(all(i["status"] == "verified" for i in state["items"]), "copy_readback_incomplete")
        ids = [i["bound_card_id"] for i in state["items"]]
        dest = path.with_name("copy-audit.json")
        result = dict(scope=scope, cards=audit_rows(state), checked_at=cj.now(), passed=False)
        cj.save(dest, result)
        chapter = fetch_chapter(scope["deck_id"], scope["chapter_id"])
        result["chapter"] = {k: chapter[k] for k in ("deck_id", "chapter_id", "chapter_name", "count", "card_ids")}
        try:
            check_chapter(scope, chapter, ids)
        except cj.JournalError as error:
            result["error"] = str(error)
            cj.save(dest, result)
            raise
        result.update(passed=True, count=chapter["count"])
        cj.save(dest, result)
        return result


def audit_current(path, state):
    dest = path.with_name("copy-audit.json")
    if not dest.exists():
        return False
    result = cj.read_json(dest)
    scope = approved(path, state)
    if not result["passed"] or result["scope"] != scope or result["cards"] != audit_rows(state):
        return False
    check_chapter(scope, result["chapter"],
                  [i["bound_card_id"] for i in state["items"]])
    return all(i["status"] == "verified" for i in state["items"])


def route(path, state, out, step):
    scope = scope_for(path, state)
    out.update(task_kind="copy", total_cards=scope["count"], copy_scope=scope,
               verified=sum(i["status"] == "verified" for i in state["items"]))
    if not path.with_name("copy-approval.json").is_file():
        require(all(i["status"] == "planned" for i in state["items"]), "copy_missing_original_authorization")
        return step("copy_confirmation", ["copy-approval.json"], "核对源清单、目标空章、数量及顺序；取得写入授权后用 approve 登记。")
    approved(path, state)
    out["write_authorization"] = "recorded"
    for i in state["items"]:
        if i["status"] not in ("planned", "verified"):
            out.update(key=i["key"], item_status=i["status"])
            return step("copy_readback", ["verified"], "只读核对副本及媒体；未知结果不重发。", blocked=i["status"] != "written")
    if out["verified"] == len(state["items"]):
        if audit_current(path, state):
            return step("delivered", [], "交付 copy-audit.json 映射和全量回读结果。")
        return step("copy_chapter", ["copy-audit.json"], "独立读取目标章全量成员、数量与顺序，运行 audit。")
    out["eligible_planned_keys"] = eligible(path, state)
    return step("copy_expand" if out["verified"] else "copy_pilot", [],
                "用 UploadTask 原样复制，写前重取源卡，逐卡独立 GET 一致再继续。")

