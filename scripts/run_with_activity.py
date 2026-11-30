#!/usr/bin/env python3
"""Run a long command while publishing Memo Studio activity status.

No progress bar: only a label/detail and elapsed time.

Usage:
    python -B run_with_activity.py --label "调试卡面渲染器" --detail "启动本地预览" -- node preview.cjs ...
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time

from activity_progress import ActivityProgress


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True)
    parser.add_argument("--detail", default="")
    parser.add_argument("--task-id", default="debug-preview")
    parser.add_argument("--stage", default="debug")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        parser.error("missing command after --")

    activity = ActivityProgress(args.task_id, args.label, args.detail, stage=args.stage)
    try:
        proc = subprocess.Popen(command)
        while proc.poll() is None:
            activity.update(args.detail)
            time.sleep(5)
        activity.update(f"进程结束（退出码 {proc.returncode}）")
        return proc.returncode
    finally:
        activity.close()


if __name__ == "__main__":
    raise SystemExit(main())
