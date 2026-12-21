"""Combine guarded API batch handoffs without rewriting cards."""
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
import uuid

import api_batch_gate as gate
from change_journal import locked, save


def load_scope(path, *, frozen=False):
    data = gate.read(path)
    keys = data.get("keys")
    gate.need(data.get("schema") == 1 and isinstance(data.get("deck_id"), str)
              and data["deck_id"].strip() and isinstance(keys, list) and keys
              and all(isinstance(k, str) and k.strip() for k in keys)
              and len(keys) == len(set(keys)), "任务清单必须有目标 deck_id 和不重复的全量稳定键 keys")
    gate.need(not frozen or data.get("kind") == "api_task_scope",
              "请先用 freeze-task 按独立来源清单冻结任务范围")
    return data


def collect(scope, journals):
    from deliver import current, health_digest
    expected = set(scope["keys"])
    seen, claimed, identities, chains = set(), set(), set(), set()
    ready, pending = [], []
    for ref in journals:
        journal = ref.resolve()
        folder = gate.gate_dir(journal)
        proof = folder / "delivery.json"
        if not gate.delivery_current(journal):
            pending.append(dict(journal=str(journal), reason="missing_or_stale_full_review"))
            continue
        record = gate.read(proof)
        proof_sha = gate.file_sha(proof)
        chain = set(record["journals"])
        gate.need(not chain & chains, "同一批次或修复链不能重复计入任务")
        chains.update(chain)
        snapshots = gate.read(record["snapshots"])["cards"]
        keys = set(snapshots)
        gate.need(keys and keys <= expected and not (keys & claimed), "批次包含任务外或重复的卡片键")
        claimed.update(keys)
        gate.need(all(s["deck_id"] == scope["deck_id"] for s in snapshots.values()),
                  "批次回读的目标牌组与任务清单不一致")
        ids = {s["card_id"] for s in snapshots.values()}
        gate.need(len(ids) == len(keys) and not ids & identities, "同一真实卡片不能重复计数")
        identities.update(ids)
        if (not record.get("evidence_txt") or record.get("reviewed_cards") != len(keys)
                or not Path(record["evidence_txt"]).is_file()
                or gate.file_sha(record["evidence_txt"]) != record.get("txt_sha256")):
            pending.append(dict(journal=str(journal), reason="missing_or_stale_final_text"))
            continue
        handoff = current(folder / "handoff.json", record["txt_sha256"], proof_sha)
        if not handoff:
            pending.append(dict(journal=str(journal), reason="preview_not_ready"))
            continue
        seen.update(keys)
        ready.append(dict(journal=str(journal), proof_sha256=proof_sha, cards=len(keys),
                          preview_url=handoff["preview_url"], health_sha256=health_digest(handoff),
                          first=min(scope["_positions"][k] for k in keys)))
    return sorted(ready, key=lambda row: row["first"]), pending, expected - seen


def index_page(rows, total):
    links = "".join(f'<li><a href="{escape(row["preview_url"], quote=True)}">批次 {n} · {row["cards"]} 张</a></li>'
                    for n, row in enumerate(rows, 1))
    return ("<!doctype html><html lang=zh><meta charset=utf-8><title>任务检查平台</title>"
            "<style>body{font:18px system-ui;max-width:42rem;margin:4rem auto;padding:0 1rem}"
            "li{margin:1rem 0}</style><h1>任务检查平台</h1>"
            f"<p>写前视觉验收及写后独立回读 {total}/{total} 张。按批次打开卡面预览。</p><ol>{links}</ol></html>").encode()


def serve(page, stamp, token):
    content = Path(page).read_bytes()
    health = json.dumps(dict(txt_sha256=stamp, token=token, media_sha256="task-index")).encode()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            routes = {"/": (content, "text/html"), "/handoff-health": (health, "application/json")}
            if self.path not in routes:
                return self.send_error(404)
            body, mime = routes[self.path]
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()


def run(args):
    from deliver import current, health_digest, launch, preview_ready, signal
    if args.route == "freeze-task":
        source = load_scope(args.plan)
        gate.save_new(args.out.resolve(), dict(schema=1, kind="api_task_scope",
                                               deck_id=source["deck_id"], keys=source["keys"]))
        return dict(status="scope_ready", cards=len(source["keys"])), 0

    path = args.scope.resolve()
    scope = load_scope(path, frozen=True)
    scope_sha = gate.file_sha(path)
    gate.need(len({p.resolve() for p in args.journal}) == len(args.journal), "重复指定同一 journal")
    scope["_positions"] = {key: n for n, key in enumerate(scope["keys"])}
    rows, pending, missing = collect(scope, args.journal)
    total = len(scope["keys"])
    if pending or missing:
        return dict(status="task_pending", expected_cards=total, ready_cards=total - len(missing),
                    missing_keys=sorted(missing), pending_batches=pending,
                    studio=signal("任务待交接", f"{total - len(missing)}/{total} 张平台就绪")), 3

    if len(rows) == 1:
        url = rows[0]["preview_url"]
        health = rows[0]["health_sha256"]
    else:
        receipt = path.with_name(path.name + ".handoff.json")
        stamp = gate.sha(json.dumps(rows, sort_keys=True).encode())
        with locked(receipt):
            old = current(receipt, stamp, scope_sha)
            if old:
                url = old["preview_url"]
            else:
                output = Path(tempfile.mkdtemp(prefix="task-preview-", dir=path.parent))
                page = output / "index.html"
                page.write_bytes(index_page(rows, total))
                token = uuid.uuid4().hex
                url, _ = launch([sys.executable, "-B", __file__, str(page), stamp, token],
                                output / "preview.log", os.environ.copy(), stamp, token, "task-index")
                old = dict(preview_url=url, token=token, txt_sha256=stamp,
                           proof_sha256=scope_sha, painted_media="task-index")
                save(receipt, old)
            health = health_digest(old)
    gate.need(gate.file_sha(path) == scope_sha and collect(scope, args.journal) == (rows, [], set()),
              "本次交接期间任务或批次证据已变化")
    return preview_ready("task", total, url, health, f"任务写前视觉验收及写后独立回读 {total}/{total}"), 0


if __name__ == "__main__":
    serve(*sys.argv[1:])
