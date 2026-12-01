#!/usr/bin/env python3
"""Update a visual-review activity line without a progress bar.

Example:
    python -B review_activity.py --done 32 --total 40 --current card-033.png
"""
from __future__ import annotations

import argparse
import sys

from activity_progress import ActivityProgress


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--done", type=int, required=True)
    parser.add_argument("--total", type=int, required=True)
    parser.add_argument("--current", default="")
    parser.add_argument("--label", default="视觉验收")
    parser.add_argument("--task-id", default="visual-review")
    parser.add_argument("--close", action="store_true")
    args = parser.parse_args()
    detail = f"{args.done}/{args.total}"
    if args.current:
        detail += f" · {args.current}"
    activity = ActivityProgress(args.task_id, args.label, detail, stage="debug")
    activity.update(detail)
    if args.close or args.done >= args.total:
        activity.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
