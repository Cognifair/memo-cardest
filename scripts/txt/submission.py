"""Write-ahead journal shared by both website TXT commit paths."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def batch_root(source, batch=None):
    source = Path(source).resolve(strict=True)
    home = next((p for p in source.parents if (p / "delivery-route.json").is_file()), None)
    if batch and Path(batch).resolve(strict=True) != (home or source.parent):
        raise ValueError("提交目录与原稿批次不符")
    return home


class Submission:
    def __init__(self, source, digest, target, count, batch=None):
        source = Path(source).resolve(strict=True)
        root = batch_root(source, batch) or source.parent
        self.path = root / "upload-attempt.json"
        self.source = source
        self.row = dict(schema=2, kind="txt", id=uuid4().hex, batch=str(root), source=str(source),
                        txt_sha256=digest, target=target, count=count, events=[])
        self.check()

    def check(self):
        if self.path.exists() and not self.row["events"]:
            raise ValueError("本批有提交记录，只读核对，不重传。")
        route = self.path.with_name("delivery-route.json")
        if route.exists():
            data = json.loads(route.read_text(encoding="utf-8-sig"))
            if (data.get("submission", "none") != "none" or data.get("delivery") != "txt-script"
                    or data.get("operation", "new") != "new"
                    or data.get("target_name", self.row["target"]) != self.row["target"]):
                raise ValueError("批次路线、目标或提交状态不允许写入，先只读核对。")
        if file_hash(self.source) != self.row["txt_sha256"]:
            raise ValueError("原稿发生变化，不继续提交。")

    def mark(self, status, **fields):
        first = not self.row["events"]
        if status in ("create_attempted", "attempted"):
            self.check()
        event = dict(status=status, at=datetime.now(timezone.utc).isoformat(), **fields)
        data = dict(self.row, status=status, events=[*self.row["events"], event])
        tmp = self.path.with_name(".upload-" + uuid4().hex)
        try:
            with tmp.open("x", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            if first:
                try:
                    os.link(tmp, self.path)
                except FileExistsError as error:
                    raise ValueError("本批已有写入尝试，不重传。") from error
            else:
                if json.loads(self.path.read_bytes()) != self.row:
                    raise ValueError("写入记录已变化，只读核对。")
                os.replace(tmp, self.path)
            self.row = data
        finally:
            tmp.unlink(missing_ok=True)

    def finish(self, proof, verified):
        fields = {}
        if proof:
            path = Path(proof).resolve(strict=True)
            fields = dict(proof=str(path), proof_sha256=file_hash(path))
        self.mark("verified" if verified and proof else "different" if not verified else "submitted", **fields)


def excel_result(folder, manifest_sha, proof=None):
    attempt = folder / "upload-attempt.json"
    if not attempt.exists():
        return
    row = json.loads(attempt.read_bytes())
    if row["batch_sha256"] != manifest_sha:
        raise ValueError("Excel 提交批次不符。")
    data = dict(attempt_sha256=file_hash(attempt))
    if proof:
        path = Path(proof).resolve(strict=True)
        data.update(proof=str(path), proof_sha256=file_hash(path))
    tmp = folder / (".readback-" + uuid4().hex)
    try:
        tmp.write_text(json.dumps(data), encoding="utf8")
        os.replace(tmp, folder / "upload-readback.json")
    finally:
        tmp.unlink(missing_ok=True)


def inspect_excel(path, row, target):
    folder = path.parent
    manifest = folder / "batch.json"
    batch = json.loads(manifest.read_bytes())
    last = json.loads((folder / "upload-readback.json").read_bytes())
    proof = Path(last["proof"])
    result = json.loads(proof.read_bytes())
    if (last["attempt_sha256"] == file_hash(path) and file_hash(manifest) == row["batch_sha256"]
            and row["target"] == batch["target"]["editor_url"]
            and (not target or target == batch["target"]["name"])
            and file_hash(folder / "modified.xlsx") == batch["modified_sha256"]
            and file_hash(proof) == last["proof_sha256"] and result["route"] == "xlsx"):
        if result["verified"] is True and result["count"] == result["matched"] == batch["total_cards"]:
            return "verified"
        return "different"
    return "uncertain"


def inspect_attempt(path, target=None, excel=False):
    """Only report verified when the same input and readback still exist."""
    try:
        row = json.loads(path.read_bytes())
        if excel:
            return inspect_excel(path, row, target)
        state = row["status"]
        if row.get("kind") != "txt" or row.get("schema") != 2:
            return "uncertain"
        if Path(row["batch"]) != path.parent or (target and row["target"] != target):
            return "uncertain"
        if state != "verified":
            return state if state in ("create_attempted", "created", "attempted", "submitted", "different") else "uncertain"
        last = row["events"][-1]
        proof = Path(last["proof"])
        result = json.loads(proof.read_bytes())
        if (last["status"] == state and file_hash(proof) == last["proof_sha256"]
                and file_hash(Path(row["source"])) == row["txt_sha256"]
                and result["verified"] is True and result["route"] == "txt"
                and result["count"] == result["matched"] == row["count"]):
            return "verified"
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
        pass
    return "uncertain"
