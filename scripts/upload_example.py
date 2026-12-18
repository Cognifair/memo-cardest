"""Reference integration, not an executable real-account uploader.

Implement an adapter using the current official API documentation. The adapter
owns credentials, request throttling, fresh GETs and field normalization. Its
classify method returns upload_task.WriteResult; never classify a timeout as a
definite rejection. No independent progress counter or notifier is needed.
"""
from upload_task import UploadTask
from api_batch_gate import eligible_keys


def upload(journal_path, adapter, *, task_uuid=None, session_id=None, visual_snapshots=None):
    """Default: no automatic write retries. A new script must use this flow."""
    with UploadTask.open(journal_path, task_uuid=task_uuid, session_id=session_id,
                         execution=adapter.execution_plan) as task:
        initial = task.snapshot()
        if initial["items"][0]["operation"] == "copy":
            return upload_copies(task, initial, adapter)
        allowed = eligible_keys(journal_path, initial)
        for item in initial["items"]:
            key = item["key"]
            if key not in allowed:
                continue  # pilot only until original-client evidence opens expansion
            if item["status"] == "verified" and (visual_snapshots is None or item["operation"] == "move"):
                continue
            if item["status"] == "planned":
                read_before_update = adapter.fetch_update_baseline if item["operation"] == "update" else None
                result = task.execute_write(key, lambda: adapter.send(item), adapter.classify,
                                            fetch_baseline=read_before_update)
                if result.kind != "confirmed":
                    break  # reject/uncertain is not progress success; no blind resend
            elif item["status"] in ("failed", "skipped"):
                continue  # explicit retry_rejected policy, if authorized, belongs here
            elif item["status"] == "uncertain" and item["bound_card_id"] is None:
                break  # unknown create ID needs separate read-only reconciliation
            current = next(i for i in task.snapshot()["items"] if i["key"] == key)
            # The callback must issue an independent GET, not reuse POST data.
            # If using a chapter endpoint, request card inclusion explicitly and
            # derive chapter membership from the actual response, never expected.
            status = task.verify(key, lambda: adapter.fetch_snapshot(current), visual_snapshots=visual_snapshots)
            if status != "verified":
                break
        return task.finish()


def upload_copies(task, initial, adapter):
    """One confirmed creation at a time; resume known IDs by GET only."""
    import copy_batch
    copy_batch.approved(task.journal, initial)
    for item in initial["items"]:
        key = item["key"]
        if item["status"] == "verified":
            continue
        if item["status"] == "planned":
            result = task.execute_write(key, lambda: adapter.create_copy(dict(item["expected"])),
                                        adapter.classify, fetch_baseline=adapter.fetch_source)
            if result.kind != "confirmed":
                return task.finish()
            cid = result.card_id
        elif item["status"] in ("written", "mismatch"):
            cid = item["bound_card_id"]
        else:
            return task.finish()
        if task.verify(key, lambda: adapter.fetch_copy(item["expected"]["deck_id"], cid)) != "verified":
            return task.finish()
    copy_batch.audit(task.journal, adapter.fetch_chapter)
    return task.finish()
