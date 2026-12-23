#!/usr/bin/env python3
"""Check TXT structure and report the next MC4 stage without declaring delivery."""
import argparse
import json
from pathlib import Path
import sys

from card_limits import limits_for
from lint_txt import lint_text


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--member", choices=("pro", "free"), default="free")
    parser.add_argument("--require-answer-line", action="store_true")
    args = parser.parse_args(argv)
    limits = limits_for(args.member)
    try:
        text = args.path.read_bytes().decode("utf-8")
    except (OSError, UnicodeError) as error:
        print(json.dumps({"status": "structure_blocked", "delivery_ready": False,
                          "next": "fix_structure", "error": str(error)}, ensure_ascii=False, indent=2))
        return 1
    result = lint_text(text, args.require_answer_line, limits["hard"], limits["soft"])
    ready = result["ok"]
    result.update(status="structure_passed" if ready else "structure_blocked",
                  delivery_ready=False,
                  next="visual_review" if ready else "fix_structure")
    print(json.dumps(result, ensure_ascii=False, indent=2), file=sys.stdout if ready else sys.stderr)
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())
