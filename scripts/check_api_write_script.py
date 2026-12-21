#!/usr/bin/env python3
"""Preflight a custom API write script before running it.

Memo Studio only sees progress from UploadTask + change-journal. A script that
POSTs cards with urllib/requests directly is not a plugin bug; it is an
unregistered writer and must be rewritten before running.
"""
from __future__ import annotations

import argparse
import ast
import re
from pathlib import Path

WRITE_VERBS = {"post", "put", "patch", "delete"}


def is_write(call: ast.Call) -> bool:
    fn = call.func
    name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
    if name in WRITE_VERBS:
        return True  # requests.post, s.post, self.session.post, imported post ...
    if name not in {"request", "Request", "urlopen"}:
        return False
    if name in {"Request", "urlopen"} and (len(call.args) > 1 or any(k.arg == "data" for k in call.keywords)):
        return True
    verbs = [k.value for k in call.keywords if k.arg == "method"]
    if name == "request":
        verbs.extend(call.args[:1])
    return any(isinstance(v, ast.Constant) and str(v.value).lower() in WRITE_VERBS for v in verbs)


def inspect_source(text: str) -> list[str]:
    if not re.search(r"(?:open\.maimemo\.com|/markji/)", text):
        return []
    try:
        tree = ast.parse(text.lstrip("\ufeff"))
    except SyntaxError as exc:
        return [f"cannot inspect Python at line {exc.lineno}"]
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
    if not any(map(is_write, calls)) and not any(
        isinstance(n, ast.Constant) and str(n.value).lower() in WRITE_VERBS for n in ast.walk(tree)
    ):
        return []
    methods = [node.func for node in calls if isinstance(node.func, ast.Attribute)]
    if not any(f.attr == "open" and (getattr(f.value, "id", None) == "UploadTask" or
                                     getattr(f.value, "attr", None) == "UploadTask") for f in methods):
        return ["raw API writer detected without UploadTask.open; check the live creator preview before writing"]
    if not any(f.attr in {"execute_write", "retry_rejected"} for f in methods):
        return ["HTTP writes must run inside UploadTask.execute_write/retry_rejected; begin/open alone does not hold the deck lock"]
    return []


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("script", help="custom Python upload script")
    args = parser.parse_args(argv)
    path = Path(args.script).resolve(strict=True)
    issues = inspect_source(path.read_text(encoding="utf-8", errors="replace"))
    if issues:
        print(f"BLOCKED: {path}")
        for issue in issues:
            print(f"- {issue}")
        print("Rewrite with UploadTask.execute_write; do not run this script.")
        return 1
    print(f"OK: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
