"""G4 v2: compare independent GET evidence before considering any screenshots."""
import json
from pathlib import Path
import tempfile

import api_batch_gate as gate
import change_journal as cj
import review_ledger as ledger
from check_txt_visual import need


def prewrite(home, binding):
    row = gate.read(home / "api-prewrite-handoff.json")
    ref = row["visual_receipt"]
    root = Path(ref["root"])
    receipt = json.loads(ledger.blob(root / "receipts", ref["sha256"]))
    need(row["proof_sha256"] == ref["sha256"] and row["bindings"] == {
        "binding_sha256": gate.file_sha(home / "binding.json")}
        and receipt["schema"] == 2 and receipt["phase"] == "prewrite"
        and receipt["policy_sha256"] == binding["review_policy_sha256"] == ledger.fingerprint(ledger.policy())
        and receipt["txt_sha256"] == row["txt_sha256"] == binding["prewrite"]["txt_sha256"]
        and receipt["plan_sha256"] == binding["prewrite"]["plan_sha256"]
        and len(receipt["records"]) == row["reviewed_cards"] == binding["prewrite"]["cards"],
        "写前视觉回执或冻结口径不匹配", 2)
    ledger.blob(root / "policies", receipt["policy_sha256"])
    return root, ref["sha256"], receipt


def evidence_ok(root, record, row, indices=None):
    try:
        if (record["fingerprint"] != row["fingerprint"] or
                record["png_sha256"] != row["png_sha256"] or
                record["content_sha256"] != row["content_sha256"]):
            return False
        return ledger.observation_matches(root, record, row, {} if indices is None else indices)
    except (KeyError, TypeError, OSError, ValueError):
        return False


def classify(items, snapshots, expected_keys, observed_keys):
    """A diagnostic mismatch can be rendered but can never become a verified write."""
    from check_api_visual import checked_snapshot
    results = {}
    seen = set()
    for n, key in enumerate(expected_keys, 1):
        item = items[key]
        actual = snapshots.get(key)
        if actual is None or not item["bound_card_id"] or item["status"] not in ("verified", "mismatch"):
            results[key] = ("insufficient_evidence", "fresh_get")
            continue
        actual = cj.snapshot(actual)
        target = dict(item["expected"], card_id=item["bound_card_id"])
        identity = (actual["deck_id"], actual["card_id"])
        if identity in seen or identity != (target["deck_id"], target["card_id"]):
            results[key] = ("insufficient_evidence", "identity")
            continue
        seen.add(identity)
        observed = item["verification"]["observed"]
        if (observed["content_sha256"] != gate.sha(actual["content"].encode()) or
                observed["content_length"] != len(actual["content"]) or
                any(observed[k] != actual[k] for k in cj.FIELDS if k != "content")):
            results[key] = ("insufficient_evidence", "stale_get")
        elif actual != target:
            results[key] = ("different", [k for k in cj.FIELDS if actual[k] != target[k]])
        elif item["status"] != "verified" or actual["grammar_version"] != 3:
            results[key] = ("insufficient_evidence", "unverified_get")
        else:
            checked_snapshot(item, actual, n)
            results[key] = ("matched", None) if key in observed_keys else ("insufficient_evidence", "visual")
    return results


def inspect(journal, *, pilot=False, snapshot_file=None):
    home = gate.gate_dir(journal)
    state = cj.validate_journal(gate.read(journal))
    items = {i["key"]: i for i in gate.body_items(state)}
    _, binding = gate.paths(journal, state, next(iter(items)))
    txt, plan, bind_sha, total = gate.prewrite_inputs(journal, state, binding)
    root, proof, receipt = prewrite(home, binding)
    data = gate.read(snapshot_file or gate.snapshots_path(journal))
    snaps = data["cards"]
    need(data["schema"] == 1 and isinstance(snaps, dict) and set(snaps) <= set(items),
         "回读含任务外目标", 2)
    keys = binding["pilot_keys"] if pilot else list(items)
    need(set(receipt["records"]) == set(items), "写前范围与目标不符", 2)
    index = json.loads(ledger.blob(root / "indices", receipt["index"]))
    rows = {row["key"]: row for row in index["cards"]}
    need(index["inputChanged"] is False and len(rows) == total and list(rows) == list(items)
         and index["binding"]["report_sha256"] == receipt["report_sha256"], "写前索引不符", 2)
    indices = {}
    valid = {k for k in keys if evidence_ok(root, receipt["records"][k], rows[k], indices)}
    outcomes = classify(items, snaps, keys, valid)
    retry = [k for k, (_, cause) in outcomes.items() if cause in ("fresh_get", "identity", "stale_get", "unverified_get")]
    exceptions = [k for k, (kind, _) in outcomes.items() if kind != "matched" and k not in retry]
    scope = dict(schema=2, mode="pilot" if pilot else "full", binding_sha256=bind_sha,
                 prewrite_sha256=proof, policy_sha256=receipt["policy_sha256"],
                 scope_sha256=ledger.fingerprint([[k, snaps.get(k), items[k]["status"]] for k in keys]),
                 outcomes=outcomes, total=len(keys), matched=sum(x[0] == "matched" for x in outcomes.values()),
                 read_only_keys=retry, visual_keys=exceptions, client_preview="not_checked")
    return scope, root, receipt, snaps, txt, plan, binding


def exception_review(args, scope, root, snapshots, plan_path):
    """Render GET bodies, never the intended bodies, and bind the exact exception set."""
    import check_txt_visual as visual
    plan = gate.read(plan_path)
    original = {c["key"]: c for c in plan["cards"]}
    cards, bodies = [], []
    for n, key in enumerate(scope["visual_keys"], 1):
        snapshot = snapshots[key]
        need(snapshot["grammar_version"] == 3, "回读语法版本不支持，不能套用 v3", 2)
        body = snapshot["content"].replace("\r\n", "\n").replace("\r", "\n")
        lines = body.split("\n")
        need(body.strip() and not any(x.strip() == "===" or x.lstrip().startswith("###") for x in lines),
             "回读正文与取证容器冲突，不代改正文", 2)
        # Diagnostics must allow seeing content that fails the original anchors.
        # Keep the independent original alongside it; this projection cannot certify equality.
        sides = [i for i, x in enumerate(lines) if x.strip() == "---"]
        cut = sides[0] if sides else len(lines)
        cards.append(dict(card=n, key=key, chapter="异常回读", source_ref=original[key]["source_ref"],
                          original=original[key], source_id=original[key]["source_id"],
                          front=["\n".join(lines[:cut])], back=["\n".join(lines[cut+1:])] if sides else []))
        bodies.append(body)
    data = ("牌组名称：异常回读\n牌组简介：诊断用\n### 异常回读\n" +
            "\n===\n".join(bodies) + "\n===\n").encode()
    plan.update(cards=cards)
    digest = ledger.fingerprint(scope)
    args.visual_plan_override = (plan, ledger.fingerprint(plan))
    args.review_phase = "readback_exceptions"
    args.extra_binding = dict(readback_sha256=digest)
    args.plan = plan_path
    args.member = "pro"
    if not args.review:
        args.output.mkdir(parents=True, exist_ok=True)
        args.output = Path(tempfile.mkdtemp(prefix="exceptions-", dir=args.output))
        args.txt = args.output / "readback-evidence.txt"
        args.txt.write_bytes(data)
        args.command = "capture"
    else:
        need(args.report and args.txt and args.txt.read_bytes() == data, "缺本次异常取证稿或内容过期", 2)
        args.command = "verify"
    from visual_progress import run_with_visual_progress
    result, code = run_with_visual_progress(args, visual.main)
    if code:
        result.update(evidence_txt=str(args.txt), visual_keys=scope["visual_keys"], guarded_delivery=False)
    return result, code


def repair_chain(journals, snapshots, scope):
    """Use the most recent independently reviewed projection for each repaired key."""
    from check_api_visual import resolve_journals
    keys = list(scope["outcomes"])
    items, hashes = resolve_journals(journals, keys)
    valid = {k for k, row in scope["outcomes"].items() if row[0] == "matched"}
    certificates = []
    for journal in journals[1:]:
        home = gate.gate_dir(journal)
        state = cj.validate_journal(gate.read(journal))
        _, bound = gate.paths(journal, state, state["items"][0]["key"])
        gate.prewrite_inputs(journal, state, bound)
        need(gate.expansion_mode(journal, state, bound), "修复批次未通过试卡回读", 2)
        archive, sha, stamp = prewrite(home, bound)
        index = json.loads(ledger.blob(archive / "indices", stamp["index"]))
        cards = {row["key"]: row for row in index["cards"]}
        need(list(cards) == [i["key"] for i in state["items"]], "修复范围与写前核验不符", 2)
        valid.difference_update(cards)
        valid.update(k for k in cards if evidence_ok(archive, stamp["records"][k], cards[k]))
        certificates.append(dict(journal=str(journal), proof=sha))
    # All GETs (including unchanged cards) must be newer than the final repair.
    need(set(snapshots) == set(keys), "修复后必须全量重新回读", 2)
    outcomes = classify(items, snapshots, keys, valid)
    scope.update(repairs=certificates, outcomes=outcomes,
                 matched=sum(kind == "matched" for kind, _ in outcomes.values()),
                 read_only_keys=[k for k,(kind,why) in outcomes.items()
                                 if kind == "insufficient_evidence" and why != "visual"],
                 visual_keys=[k for k,(kind,why) in outcomes.items() if kind == "different" or why == "visual"],
                 scope_sha256=ledger.fingerprint([[k,snapshots[k],items[k]["status"]] for k in keys]))
    return hashes


def repaired_projection(journals, snapshots, root):
    from check_api_visual import prepare
    first = gate.read(gate.gate_dir(journals[0]) / "binding.json")
    data, _, _ = prepare(gate.read(first["prewrite"]["original_plan"]), journals, snapshots)
    # Media for live preview must come from the same reviewed card, not a previous revision.
    images = {}
    for journal in journals:
        home = gate.gate_dir(journal)
        archive, _, stamp = prewrite(home, gate.read(home / "binding.json"))
        rows = json.loads(ledger.blob(archive / "indices", stamp["index"]))["cards"]
        for row in rows:
            images[row["key"]] = row.get("media", [])
    checks = [dict(kind="image_origin_unverified", value=m["id"], imageSha256=m["image_sha256"])
              for media in images.values() for m in media]
    metadata = ledger.encode(dict(mediaReferences=checks, clientChecks=checks, purpose="preview_media_only"))
    txt = root / "projections" / ledger.store(root / "projections", data)
    report = root / "reports" / ledger.store(root / "reports", metadata)
    return txt, report


def reconcile(args):
    journal = args.journal.resolve()
    home = gate.gate_dir(journal)
    journals = [journal] + [j.resolve() for j in getattr(args, "repair_journal", [])]
    path = getattr(args, "snapshots", None) or gate.snapshots_path(journal)
    need(not args.pilot or (len(journals) == 1 and path.resolve() == gate.snapshots_path(journal)),
         "试卡只使用原批次当前回读", 2)
    original = [gate.file_sha(f) for f in [*journals, path]]
    scope, root, receipt, snapshots, txt, plan, binding = inspect(journal, pilot=args.pilot, snapshot_file=path)
    if len(journals) > 1:
        need(original[:-1] == repair_chain(journals, snapshots, scope), "修复证据变化", 2)
    if scope["read_only_keys"] and not any(kind == "different" for kind, _ in scope["outcomes"].values()):
        return dict(scope, status="reconcile_get", guarded_delivery=False), 3
    exceptions = scope["visual_keys"]
    if exceptions:
        result, code = exception_review(args, scope, root, snapshots, plan)
        if code:
            return result, code
        scope["exception_review"] = result["visual_receipt"]
    if not args.pilot:
        scope.update(journal_hashes=original[:-1], snapshots_sha256=original[-1])
    record = ledger.store(root / "readbacks", ledger.encode(scope))
    ref = dict(root=str(root), sha256=record, prewrite_sha256=scope["prewrite_sha256"])
    if any(kind == "different" for kind, _ in scope["outcomes"].values()):
        return dict(scope, status="different", receipt=ref, guarded_delivery=False,
                    reason="已记录差异，视觉复审不能消除回读不一致；先解决差异再独立回读"), 2
    if scope["read_only_keys"]:
        return dict(scope, status="reconcile_get", guarded_delivery=False), 3
    need(original == [gate.file_sha(f) for f in [*journals, path]], "核对期间回读或清单发生变化", 2)
    result = dict(status="pass", scope=scope["mode"], matched=scope["matched"],
                  reviewed_cards=scope["total"], postwrite_visual_cards=len(exceptions),
                  readback_receipt=ref, client_preview="not_checked", guarded_delivery=False)
    if args.pilot:
        basis = gate.expansion_basis(journal, gate.read(journal), binding)
        cj.save(home / "readback-pilot.json", dict(**basis, readback_receipt=ref))
    else:
        report = root / "reports" / receipt["report_sha256"]
        ledger.blob(root / "reports", receipt["report_sha256"])
        if len(journals) > 1:
            txt, report = repaired_projection(journals, path, root)
        result.update(plan_sha256=binding["full_plan_sha256"], report=str(report),
                      report_sha256=gate.file_sha(report), evidence_txt=str(txt),
                      txt_sha256=gate.file_sha(txt), api_journal_hashes=original[:-1],
                      api_snapshots_sha256=original[-1])
        result["guarded_delivery"] = gate.retain_delivery(journals, path, result)
    return result, 0


def validate(ref, home, binding, pilot):
    root, proof, _ = prewrite(home, binding)
    doc = json.loads(ledger.blob(root / "readbacks", ref["sha256"]))
    keys = binding["pilot_keys"] if pilot else [c["key"] for c in gate.read(home / "prewrite-plan.json")["cards"]]
    need(doc["mode"] == ("pilot" if pilot else "full") and doc["prewrite_sha256"] == proof
         and doc["binding_sha256"] == gate.file_sha(home / "binding.json") and not doc["read_only_keys"]
         and set(doc["outcomes"]) == set(keys) and doc["total"] == len(keys)
         and all(v[0] == "matched" or v == ["insufficient_evidence", "visual"] for v in doc["outcomes"].values()),
         "回读回执不完整或不属于本批", 2)
    for repair in doc.get("repairs", []):
        other = gate.gate_dir(repair["journal"])
        _, seal, _ = prewrite(other, gate.read(other / "binding.json"))
        need(seal == repair["proof"], "修复回执失效", 2)
    if doc["visual_keys"]:
        review = doc["exception_review"]
        extra = json.loads(ledger.blob(root / "receipts", review["sha256"]))
        scope = {k: v for k, v in doc.items() if k not in ("exception_review", "journal_hashes", "snapshots_sha256")}
        need(extra["phase"] == "readback_exceptions" and extra["readback_sha256"] == ledger.fingerprint(scope)
             and set(extra["records"]) == set(doc["visual_keys"]), "异常复审证据不符", 2)
    return doc
