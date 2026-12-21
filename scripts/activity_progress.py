#!/usr/bin/env python3
"""Activity status for Memo Studio (no progress bar).

Use for debugging / setup work that has a meaningful label but no reliable
total. It writes a short-lived activity record; the island shows the label and
detail while fresh, then hides it.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from upload_task import registry_dir


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def activity_dir() -> Path:
    target = registry_dir().parent / "activity"
    target.mkdir(parents=True, exist_ok=True)
    return target


class ActivityProgress:
    def __init__(self, task_id: str, label: str, detail: str = "", *, stage: str = "debug", preview=None):
        self.task_id = task_id
        self.label = label
        self.detail = detail
        self.stage = stage
        self.preview = preview
        self.session_id = (os.environ.get("DSH_SESSION_ID") or "").strip()
        if self.session_id and not self.session_id.startswith("session-"):
            self.session_id = "session-" + self.session_id
        digest = hashlib.sha1(task_id.encode("utf-8")).hexdigest()[:20]
        self.path = activity_dir() / f"activity-{digest}.json"
        self.started_at = _now()
        # Repeated CLI updates should keep the original elapsed-time anchor.
        try:
            old = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(old.get("started_at"), str):
                self.started_at = old["started_at"]
        except (OSError, ValueError):
            pass
        self.closed = False
        self.update(detail)

    def update(self, detail: str = "") -> None:
        if self.closed:
            return
        if detail:
            self.detail = detail
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps({
            "protocol_version": 1,
            "kind": "activity",
            "task_id": self.task_id,
            "session_id": self.session_id,
            "phase": "active",
            "stage": self.stage,
            "label": self.label,
            "detail": self.detail,
            **({"creator_preview": self.preview} if self.preview else {}),
            "started_at": self.started_at,
            "updated_at": _now(),
            "pid": os.getpid(),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def close(self) -> None:
        if self.closed:
            return
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            payload.update(phase="closed", updated_at=_now())
            tmp = self.path.with_suffix(self.path.suffix + ".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            pass
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False


def creator_signal(label, detail, preview=None):
    """A Studio notice is neither a chat message nor consent to write."""
    session = os.environ.get("DSH_SESSION_ID", "").strip()
    if not session:
        return "no_session"
    try:
        ActivityProgress("creator-handoff-" + session, label, detail, preview=preview, stage="creator_handoff")
        return "registered"
    except (OSError, ValueError, RuntimeError):
        return "unavailable"
