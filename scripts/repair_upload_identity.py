#!/usr/bin/env python3
"""Repair upload registrations whose journal was legitimately finalized.

This is for completed/aborted tasks only. It recomputes identity_digest from
the existing journal and updates the registration record; it never edits the
journal and never touches a running task.

Usage:
    python -B repair_upload_identity.py --session session-... --apply
    python -B repair_upload_identity.py --registry C:\\...\\tasks --apply
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import upload_task


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--registry", default=None)
    parser.add_argument("--session", default=None)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    registry = Path(args.registry).expanduser() if args.registry else upload_task.registry_dir()
    changed = []
    for path in sorted(registry.glob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if record.get("protocol_version") != 1:
            continue
        if args.session and record.get("session_id") != args.session:
            continue
        if record.get("lifecycle") not in ("completed", "aborted"):
            continue
        journals = record.get("journals") or []
        if not journals:
            continue
        try:
            root = upload_task.cj.validate_journal(upload_task.cj.read_json(journals[0]))
            digest = upload_task.identity_digest(root)
        except Exception as error:
            print(f"SKIP {path.name}: journal invalid ({error})", file=sys.stderr)
            continue
        if digest == record.get("identity_digest"):
            continue
        changed.append((path, record, digest))
    if not changed:
        print("NO_MISMATCH")
        return 0
    for path, record, digest in changed:
        print(f"{path.name}\t{record.get('task_id')}\t{record.get('lifecycle')}\t{record.get('identity_digest','')[:12]} -> {digest[:12]}")
    if not args.apply:
        print("DRY_RUN: pass --apply to update", file=sys.stderr)
        return 0
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for path, record, digest in changed:
        backup = path.with_name(path.name + f".bak-identity-{stamp}")
        shutil.copy2(path, backup)
        record["identity_digest"] = digest
        record["identity_repaired_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        record["revision"] = int(record.get("revision") or 0) + 1
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
        print(f"REPAIRED {path.name} backup={backup.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
