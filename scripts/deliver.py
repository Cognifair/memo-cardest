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
from activity_progress import ActivityProgress
from change_journal import locked, save


def reachable(url, txt_sha, token, painted_media):
    match = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})/", url)
    if not match or int(match[1]) > 65535:
        return False
    connection = http.client.HTTPConnection("127.0.0.1", int(match[1]), timeout=2)
    try:
        connection.request("GET", "/handoff-health")
        response = connection.getresponse()
        return response.status == 200 and json.loads(response.read(1024)) == {
            "txt_sha256": txt_sha, "token": token, "media_sha256": painted_media}
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def current(path, txt_sha, proof_sha, media_sha=None, *, match_media=False):
    try:
        row = gate.read(path)
        if (row["txt_sha256"] == txt_sha and row["proof_sha256"] == proof_sha
                and (not match_media or row.get("media_sha256") == media_sha)
                and reachable(row["preview_url"], txt_sha, row["token"], row["painted_media"])):
            return row
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def start_preview(txt, txt_sha, folder, manifest, painted_media):
    out = Path(tempfile.mkdtemp(prefix="creator-preview-", dir=folder))
    log = out / "preview.log"
    token = uuid.uuid4().hex
    env = dict(os.environ, MARKJI_PREVIEW_PORT="0", MARKJI_PREVIEW_HANDOFF_TOKEN=token)
    renderer = Path(__file__).parent / "markji-preview" / "markji-preview.cjs"
    argv = ["node", str(renderer), str(txt), str(out), "--serve"]
    if manifest:
        argv += ["--media-manifest", str(manifest)]
    return launch(argv, log, env, txt_sha, token, painted_media)


def launch(argv, log, env, txt_sha, token, painted_media):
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
                if reachable(url, txt_sha, token, painted_media):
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
    proof = visual.digest((result["report_sha256"] + result["plan_sha256"] +
                           gate.file_sha(args.review)).encode())
    return args.txt.resolve(), result["txt_sha256"], report, report.parent, proof, result["reviewed_cards"]


def signal(label, detail):
    session = os.environ.get("DSH_SESSION_ID", "").strip()
    if not session:
        return "no_session"
    try:
        ActivityProgress("creator-handoff-" + session, label, detail)
        return "sent"
    except (OSError, ValueError, RuntimeError):
        return "unavailable"


def deliver(args):
    txt, txt_sha, report, folder, proof, count = evidence(args)
    path = folder / "handoff.json"
    gate.need(gate.file_sha(txt) == txt_sha, "最终稿已变化，必须按当前稿重新验收")
    media = args.media_manifest.resolve() if args.media_manifest else None
    capture = gate.read(report)
    refs = capture.get("mediaReferences", [])
    try:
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
            row = current(path, txt_sha, proof, media_sha, match_media=True)
            if not row:
                url, token = start_preview(txt, txt_sha, folder, media, painted_media)
                row = dict(schema=1, preview_url=url, token=token, txt_sha256=txt_sha,
                           proof_sha256=proof, media_sha256=media_sha,
                           painted_media=painted_media, reviewed_cards=count)
            gate.need(gate.file_sha(txt) == txt_sha and
                      (not media or gate.file_sha(media) == media_sha), "启动期间最终稿或媒体清单已变化")
            if args.route == "api":
                gate.need(gate.delivery_current(args.journal) and
                          gate.file_sha(folder / "delivery.json") == proof, "API 验收证据已变化")
            save(path, row)
    except (OSError, ValueError, RuntimeError) as exc:
        return dict(status="handoff_pending", reason=str(exc),
                    studio=signal("验收通过 · 待交接", str(exc))), 3
    url = row["preview_url"]
    return dict(status="batch_complete" if args.route == "api" else "complete",
                preview_url=url, handoff=str(path), reviewed_cards=count,
                scope="batch" if args.route == "api" else "task",
                studio=signal("批次完成" if args.route == "api" else "任务完成",
                              f"{count} 张已验收 · 检查平台已就绪"),
                final_message=f"{'本批' if args.route == 'api' else ''}全量视觉验收 {count}/{count} · [打开检查平台]({url}) · 真实客户端未验"), 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    routes = parser.add_subparsers(dest="route", required=True)
    txt = routes.add_parser("txt")
    api = routes.add_parser("api")
    task = routes.add_parser("task")
    task.add_argument("--scope", type=Path, required=True)
    task.add_argument("--journal", type=Path, action="append", required=True)
    freeze = routes.add_parser("freeze-task")
    freeze.add_argument("--plan", type=Path, required=True)
    freeze.add_argument("--out", type=Path, required=True)
    api.add_argument("--journal", required=True, type=Path)
    txt.add_argument("txt", type=Path)
    for field in ("plan", "report", "review"):
        txt.add_argument("--" + field, required=True, type=Path)
    txt.add_argument("--width", type=visual.card_width_arg)
    for route in (api, txt):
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
