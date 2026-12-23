#!/usr/bin/env python3
"""MC4 TXT module: validation, G4-bound delivery, and opt-in Markji workflows."""
import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def run(script, args):
    command = [sys.executable, "-B", str(HERE / script), *args]
    return subprocess.call(command)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "web-media":
        return run("web_media.py", argv[1:])
    if argv and argv[0] == "import-txt":
        return run("import_txt.py", argv[1:])
    if argv and argv[0] == "bulk-edit":
        return run("bulk_edit.py", argv[1:])
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)

    lint = commands.add_parser("lint", help="validate TXT container structure")
    lint.add_argument("path")
    lint.add_argument("--char-limit", type=int)
    lint.add_argument("--warn-limit", type=int)
    lint.add_argument("--require-answer-line", action="store_true")

    for action, help_text in [
        ("validate", "check structure and size; continue to G4"),
        ("finalize", "legacy alias for validate; never prints a tutorial"),
        ("deliver", "prepare handoff with a matching live G4 receipt"),
    ]:
        sub = commands.add_parser(action, help=help_text)
        sub.add_argument("path")
        sub.add_argument("--member", choices=["pro", "free"], default="free")
        sub.add_argument("--require-answer-line", action="store_true")
        if action == "deliver":
            sub.add_argument("--receipt", required=True)
            sub.add_argument("--no-guide", action="store_true", help="omit tutorial on explicit request")

    commands.add_parser("guide", help="print import tutorial and copy GIF to CWD")
    commands.add_parser("web-media", help="opt-in Markji browser media round trip")
    commands.add_parser("import-txt", help="preview or import a local TXT in Markji")
    commands.add_parser("bulk-edit", help="edit existing cards via the website's native Excel workflow")

    args = parser.parse_args(argv)
    if args.action == "lint":
        return run("lint_txt.py", argv[1:])
    if args.action in {"validate", "finalize"}:
        extra = ["--member", args.member]
        if args.require_answer_line:
            extra.append("--require-answer-line")
        return run("validate_txt.py", [args.path, *extra])
    if args.action == "deliver":
        extra = ["--receipt", args.receipt, "--member", args.member]
        if args.require_answer_line:
            extra.append("--require-answer-line")
        if args.no_guide:
            extra.append("--no-guide")
        return run("deliver_txt.py", [args.path, *extra])
    return run("import_guide.py", [])


if __name__ == "__main__":
    raise SystemExit(main())
