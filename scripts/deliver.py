"""Verify final evidence, start the local creator preview and signal Memo Studio."""
import argparse
from contextlib import suppress
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import uuid

import api_batch_gate as gate
import check_txt_visual as visual
from activity_progress import creator_signal as signal
from change_journal import locked, save


def reachable(url, txt_sha, token, painted_media, scope_sha=None):
    if not isinstance(url, str):
        return False
    match = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})/", url)
    if not match or int(match[1]) > 65535:
        return False
    connection = http.client.HTTPConnection("127.0.0.1", int(match[1]), timeout=2)
    try:
        connection.request("GET", "/handoff-health")
        response = connection.getresponse()
        expected = {"txt_sha256": txt_sha, "token": token, "media_sha256": painted_media}
        if scope_sha:
            expected["scope_sha256"] = scope_sha
        return response.status == 200 and json.loads(response.read(1024)) == expected
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def scope_sha256(row):
    scope = {key: row[key] for key in ("purpose", "proof_sha256", "reviewed_cards", "bindings")}
    return gate.sha(json.dumps(scope, sort_keys=True, separators=(",", ":")).encode("ascii"))


def current(path, txt_sha, proof_sha, media_sha=None, *, match_media=False, scope=None):
    try:
        row = gate.read(path)
        if (row["txt_sha256"] == txt_sha and row["proof_sha256"] == proof_sha
                and (not match_media or row.get("media_sha256") == media_sha)
                and (scope is None or (row.get("schema") == 2 and scope_sha256(row) == scope))
                and reachable(row["preview_url"], txt_sha, row["token"], row["painted_media"],
                              scope or row.get("prewrite_scope"))):
            return row
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def start_preview(txt, txt_sha, folder, manifest, painted_media, scope_sha=None, *, version=None):
    out = Path(tempfile.mkdtemp(prefix="creator-preview-", dir=folder))
    log = out / "preview.log"
    token = uuid.uuid4().hex
    env = dict(os.environ, MARKJI_PREVIEW_PORT="0", MARKJI_PREVIEW_HANDOFF_TOKEN=token)
    env["MARKJI_PREVIEW_HANDOFF_SCOPE"] = scope_sha or ""
    if version:
        env["MARKJI_PREVIEW_EXPECTED_VERSION"] = version
    renderer = Path(__file__).parent / "markji-preview" / "markji-preview.cjs"
    argv = ["node", str(renderer), str(txt), str(out), "--serve"]
    if manifest:
        argv += ["--media-manifest", str(manifest)]
    return launch(argv, log, env, txt_sha, token, painted_media, scope_sha)


def launch(argv, log, env, txt_sha, token, painted_media, scope_sha=None):
    opts = (dict(creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
            if os.name == "nt" else dict(start_new_session=True))
    with log.open("wb") as fp:
        proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=fp, stderr=fp,
                                env=env, **opts)
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and proc.poll() is None:
            content = log.read_text(encoding="utf-8", errors="replace")
            for url in re.findall(r"http://127\.0\.0\.1:[0-9]+/", content):
                if reachable(url, txt_sha, token, painted_media, scope_sha):
                    return url, token
            time.sleep(.15)
        raise ValueError(f"检查平台没有就绪；见 {log}")
    except BaseException:
        if proc.poll() is None:
            with suppress(OSError):
                proc.terminate()
        raise


def evidence(args):
    if args.route == "api":
        journal = args.journal.resolve()
        folder = gate.gate_dir(journal)
        proof = folder / "delivery.json"
        gate.need(gate.delivery_current(journal), "当前批次没有有效的全量 API 视觉回执")
        record = gate.read(proof)
        gate.need("evidence_txt" in record, "旧回执缺最终稿绑定，请用原 G4 verify 复验")
        txt = Path(record["evidence_txt"])
        return (txt, record["txt_sha256"], Path(record["report"]), folder,
                gate.file_sha(proof), record["reviewed_cards"])
    args.command = "verify"
    result, code = visual.main(args)
    gate.need(code == 0 and result.get("status") == "pass", result.get("reason", "TXT 尚未通过全量视觉验收"))
    report = args.report.resolve()
    args.visual_receipt = result.get("visual_receipt")
    proof = visual.digest((result["report_sha256"] + result["plan_sha256"] +
                           gate.file_sha(args.review)).encode())
    if args.visual_receipt:
        proof = args.visual_receipt["sha256"]
    return args.txt.resolve(), result["txt_sha256"], report, report.parent, proof, result["reviewed_cards"]


def health_digest(row):
    """Bind Studio to the exact live server and projection, without exporting its token."""
    expected = dict(txt_sha256=row["txt_sha256"], token=row["token"], media_sha256=row["painted_media"])
    if row.get("purpose") or row.get("prewrite_scope"):
        expected["scope_sha256"] = row.get("prewrite_scope") or scope_sha256(row)
    return gate.sha(json.dumps(expected, sort_keys=True, separators=(",", ":")).encode("ascii"))


def preview_ready(scope, count, url, health, summary, **fields):
    """Only the host can observe a link in an actual assistant reply."""
    title = {"prewrite": "写前检查平台", "batch": "本批检查平台", "task": "最终检查平台"}[scope]
    prompt = {"prewrite": "先发链接，已有本批授权则继续，缺授权只确认实际上传或写入。",
              "batch": "本批平台就绪；继续 deliver.py task，在最终回复给出总入口。",
              "task": "交付回复必须含此链接；文件、命令输出和面板状态不能代替。"}[scope]
    if scope == "prewrite" and fields.get("purpose") == "api-prewrite":
        prompt = "先发链接，核对本批原任务。普通新增已明确委托导入时直接继续，不再问写入批准；仅准备或预览则停。"
    return dict(status="preview_ready", scope=scope, chat_delivery="pending",
                final_message=f"[打开检查平台]({url}) · {summary} · 真实客户端未验",
                next_action=prompt + "不等用户打开、签收或代验。",
                preview_url=url, reviewed_cards=count,
                studio=signal(title + "已就绪", f"{count} 张 · 待发链接",
                              dict(scope=scope, url=url, health_sha256=health, cards=count)), **fields)


def deliver(args):
    purpose = getattr(args, "purpose", None)
    bound_inputs = getattr(args, "bind_input", ())
    bindings = {}
    if args.route == "api-prewrite":
        args.txt, args.plan, binding_sha, _ = gate.prewrite_inputs(args.journal)
        purpose = "api-prewrite"
        bindings["binding_sha256"] = binding_sha
    if purpose in ("apkg", "api-media"):
        gate.need(bound_inputs and (purpose != "apkg" or len(bound_inputs) >= 2),
                  "上传前回执必须绑定本次要上传的素材；APKG 先绑定模板，再按顺序绑定每个包")
        bindings["files"] = input_fingerprints(bound_inputs)
    elif purpose == "xlsx-edit":
        gate.need([file.name for file in bound_inputs] == ["batch.json", "modified.xlsx"],
                  "Excel 改卡按顺序绑定同批 batch.json、modified.xlsx")
        bindings["files"] = input_fingerprints(bound_inputs)
    else:
        gate.need(not bound_inputs, "--bind-input 只用于 APKG、API 媒体或 Excel 改卡上传前")
    txt, txt_sha, report, folder, proof, count = evidence(args)
    if purpose == "xlsx-edit":
        gate.need(txt.name == "preview.txt" and all(file.resolve().parent == txt.resolve().parent for file in bound_inputs),
                  "Excel 改卡预览稿和两个绑定文件必须在同一批次目录")
        batch = gate.read(bound_inputs[0])
        keys = batch.get("changed_card_ids")
        # The built-in TXT module rebuilds v1 (body edits) or v2 (image replacements) before upload.
        schema = batch.get("schema")
        gate.need(type(schema) is int and schema in (1, 2) and batch.get("preview_sha256") == txt_sha
                  and batch.get("modified_sha256") == bindings["files"][1][1]
                  and isinstance(keys, list) and len(keys) == count and all(isinstance(key, str) for key in keys)
                  and len(set(keys)) == count, "Excel 定稿、预览和已验卡数不属于同一批次")
    if purpose == "api-prewrite":
        folder = gate.gate_dir(args.journal)
    path = folder / (f"{purpose}-handoff.json" if purpose else "handoff.json")
    gate.need(gate.file_sha(txt) == txt_sha, "最终稿已变化，必须按当前稿重新验收")
    media = args.media_manifest.resolve() if args.media_manifest else None
    capture = gate.read(report)
    refs = capture.get("mediaReferences", [])
    try:
        paste = None
        if purpose == "txt-import":
            paste = report.parent / "web-paste.txt"
            bindings["web_paste_sha256"] = capture["webImport"]["webPasteSha256"]
            gate.need(gate.file_sha(paste) == bindings["web_paste_sha256"], "已经验收的网页粘贴稿已变化")
        data = dict(schema=2 if purpose else 1, txt_sha256=txt_sha, proof_sha256=proof, reviewed_cards=count)
        if getattr(args, "visual_receipt", None):
            data["visual_receipt"] = args.visual_receipt
        if purpose:
            data.update(purpose=purpose, bindings=bindings)
        scope = scope_sha256(data) if purpose else None
        gate.need(not refs or media, "本批含图，交付时必须传入验收用的 --media-manifest")
        images = {}
        for check in capture.get("clientChecks", []):
            if check["kind"] == "image_origin_unverified":
                key, digest = check["value"], check["imageSha256"]
                gate.need(key not in images or images[key] == digest, "同一图片的验收哈希不一致")
                images[key] = digest
        if not images:
            media = None
        media_sha = gate.file_sha(media) if media else None
        painted_media = visual.digest(json.dumps(sorted(images.items()), separators=(",", ":")).encode())
        with locked(path):
            row = current(path, txt_sha, proof, media_sha, match_media=True, scope=scope)
            if not row and args.route == "api" and "readback_receipt" in gate.read(folder / "delivery.json"):
                before = folder / "api-prewrite-handoff.json"
                previous = gate.read(before)
                if (previous["proof_sha256"] == gate.read(folder / "delivery.json")["readback_receipt"].get("prewrite_sha256")
                        and current(before, txt_sha, previous["proof_sha256"], media_sha,
                                    match_media=True, scope=scope_sha256(previous))):
                    row = dict(data, preview_url=previous["preview_url"], token=previous["token"],
                               media_sha256=media_sha, painted_media=painted_media,
                               prewrite_scope=scope_sha256(previous))
            if not row:
                url, token = start_preview(txt, txt_sha, folder, media, painted_media, scope,
                                           version=(capture.get("previewUpdate") or {}).get("version"))
                row = dict(data, preview_url=url, token=token, media_sha256=media_sha, painted_media=painted_media)
            gate.need(gate.file_sha(txt) == txt_sha and
                      (not media or gate.file_sha(media) == media_sha) and
                      (not paste or gate.file_sha(paste) == bindings["web_paste_sha256"]),
                      "启动期间最终稿、网页粘贴稿或媒体清单已变化")
            if args.route == "api":
                gate.need(gate.delivery_current(args.journal) and
                          gate.file_sha(folder / "delivery.json") == proof, "API 验收证据已变化")
            if args.route == "api-prewrite":
                gate.need(gate.prewrite_inputs(args.journal)[2] == binding_sha, "API 待写批次在交接时已变化")
            if bound_inputs:
                gate.need(input_fingerprints(bound_inputs) == bindings["files"], "待上传的附件在交接时已变化")
            save(path, row)
    except (OSError, ValueError, RuntimeError) as exc:
        return dict(status="handoff_pending", reason=str(exc),
                    studio=signal("验收通过 · 待交接", "检查平台未就绪")), 3
    url = row["preview_url"]
    if purpose:
        return preview_ready("prewrite", count, url, health_digest(row), f"写前视觉验收 {count}/{count}",
                             handoff=str(path), purpose=purpose, write_authorization="not_checked"), 0
    label = f"全量视觉验收 {count}/{count}"
    if args.route == "api":
        record = gate.read(folder / "delivery.json")
        if "readback_receipt" in record:
            label = f"写前视觉验收 {count}/{count} · 写后视觉复审 {record['postwrite_visual_cards']} 张 · 独立回读一致"
    scope = "batch" if args.route == "api" else "task"
    return preview_ready(scope, count, url, health_digest(row), label, handoff=str(path)), 0


def input_fingerprints(files):
    return [[file.name, gate.file_sha(file)] for file in map(Path, files)]


def require_asset_upload(receipt, projection, files):
    """Call before a custom OpenAPI file upload. This never grants user consent."""
    path = Path(receipt)
    row = gate.read(path)
    gate.need(row.get("purpose") == "api-media" and bool(files) and
              row.get("bindings") == {"files": input_fingerprints(files)} and
              current(path, gate.file_sha(projection), row["proof_sha256"], scope=scope_sha256(row)),
              "待上传的 API 媒体未通过当前检查平台交接")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    routes = parser.add_subparsers(dest="route", required=True)
    txt = routes.add_parser("txt")
    api = routes.add_parser("api")
    prewrite = routes.add_parser("api-prewrite")
    task = routes.add_parser("task")
    task.add_argument("--scope", type=Path, required=True)
    task.add_argument("--journal", type=Path, action="append", required=True)
    freeze = routes.add_parser("freeze-task")
    freeze.add_argument("--plan", type=Path, required=True)
    freeze.add_argument("--out", type=Path, required=True)
    api.add_argument("--journal", required=True, type=Path)
    prewrite.add_argument("--journal", required=True, type=Path)
    txt.add_argument("txt", type=Path)
    txt.add_argument("--plan", required=True, type=Path)
    txt.add_argument("--purpose", choices=("txt-import", "apkg", "api-media", "xlsx-edit"))
    txt.add_argument("--bind-input", type=Path, action="append", default=[])
    for route in (txt, prewrite):
        for field in ("report", "review"):
            route.add_argument("--" + field, required=True, type=Path)
        route.add_argument("--width", type=visual.card_width_arg)
    for route in (api, txt, prewrite):
        route.add_argument("--media-manifest", type=Path)
    try:
        args = parser.parse_args(argv)
        if args.route in ("task", "freeze-task"):
            from task_delivery import run
            result, code = run(args)
        else:
            result, code = deliver(args)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        result, code = dict(status="blocked", reason=str(exc)), 2
    print(json.dumps(result, ensure_ascii=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
