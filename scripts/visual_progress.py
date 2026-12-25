"""Best-effort DSH status for G4; never changes the visual gate verdict."""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from uuid import uuid4

from scan_progress import ScanProgress, _session_id
from activity_progress import creator_signal
from upload_task import RegistryUnavailable


def run_with_visual_progress(args, run):
    if args.command not in {"capture", "verify"} or not _session_id():
        return run(args)
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
        cards = args.visual_plan_override[0]["cards"] if getattr(args, "visual_plan_override", None) else plan["cards"]
    except (OSError, ValueError, KeyError, TypeError):
        cards = None
    if not isinstance(cards, list) or not cards:
        return run(args)
    # Retire an older draft even if capture dies or the agent skips deliver.py.
    # Exclude API readback subsets and diagnostic runs.
    if not hasattr(args, "journal") and not plan.get("diagnostic_only"):
        creator_signal("检查平台待交接", "AI 核验中，无须代验")
    directory = None
    try:
        directory = TemporaryDirectory(prefix="memo-visual-progress-")
        args.visual_progress_file = Path(directory.name) / "count"
        pulse = ScanProgress("visual-" + uuid4().hex, len(cards),
                             unit="visual_" + args.command)
    except (OSError, ValueError, KeyError, TypeError, RegistryUnavailable):
        if directory:
            directory.cleanup()
        print("Memo Studio: AI视觉检查进度不可用", file=sys.stderr)
        return run(args)
    stop = Event()

    def captured():
        try:
            return max(pulse.done, int(args.visual_progress_file.read_text(encoding="ascii")))
        except (OSError, ValueError):
            return pulse.done

    def heartbeat():
        while not stop.wait(1):
            try:
                pulse.total = getattr(args, "visual_scope_total", pulse.total)
                pulse.update(captured())
            except OSError:
                pass

    worker = Thread(target=heartbeat, daemon=True)
    worker.start()
    result = {}
    try:
        result, code = run(args)
        return result, code
    except Exception as error:
        if getattr(error, "code", None) == 2:
            result = {"status": "block"}
        raise
    finally:
        stop.set()
        worker.join()
        status = result.get("status")
        pulse.total = getattr(args, "visual_scope_total", pulse.total)
        pulse.unit = {"awaiting_visual_review": "visual_pending", "pass": "visual_pass",
                      "block": "visual_block"}.get(status, "visual_unverified")
        try:
            done = pulse.total if status == "pass" else captured()
            if status == "awaiting_visual_review":
                # Legacy pending signals encode screenshot counts, never observations.
                done = 0
                if "reviewed_cards" in result:
                    pulse.total = result["total_cards"]
                    done = result["reviewed_cards"]
                    pulse.unit = "visual_review" if done < pulse.total else "visual_ready"
            if status == "pass" and getattr(args, "review_phase", None) == "readback_exceptions":
                # Reconciliation may still block delivery after the images are checked.
                pulse.unit = "visual_verify"
            pulse.close(done)
        except OSError:
            pass
        directory.cleanup()
