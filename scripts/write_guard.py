"""Machine-local worker exclusion and cooperative stop for card writes."""
import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path

from single_instance import AlreadyRunning, single_instance


class WriteStopped(RuntimeError):
    pass


def paths(deck_id):
    # Independent of the progress registry, DSH session, journal and cwd.
    root = Path.home() / ".memo-cardest" / "write-control"
    stem = hashlib.sha256(deck_id.encode("utf-8")).hexdigest()
    return root / (stem + ".worker.lock"), root / (stem + ".stop")


def require_running(deck_id):
    _, stop = paths(deck_id)
    try:
        stop.stat()
    except FileNotFoundError:
        return
    raise WriteStopped("deck_write_stop_requested")


@contextmanager
def worker(deck_id):
    lock, _ = paths(deck_id)
    with single_instance(lock):
        require_running(deck_id)
        yield


def control(command, deck_id):
    lock, stop = paths(deck_id)
    if command == "request-stop":
        stop.parent.mkdir(parents=True, exist_ok=True)
        stop.touch(exist_ok=True)
    try:
        with single_instance(lock):
            if command == "clear-stop":
                stop.unlink(missing_ok=True)
            return {"stop_requested": stop.exists(), "guarded_worker": "not_holding_lock",
                    "in_flight_or_legacy_writer_excluded": False}
    except AlreadyRunning:
        if command == "clear-stop":
            raise
        return {"stop_requested": stop.exists(), "guarded_worker": "holding_lock",
                "in_flight_or_legacy_writer_excluded": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("request-stop", "status", "clear-stop"))
    parser.add_argument("--deck-id", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(control(args.command, args.deck_id)))
    except (AlreadyRunning, OSError) as error:
        print(json.dumps({"status": "blocked", "reason": str(error)}))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
