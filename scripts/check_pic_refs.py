"""Check the ID/ prefix of native Markji Pic references; never read media or use a network."""
import argparse
import json
from pathlib import Path
import re


PIC_START = re.compile(r"\[Pic#", re.IGNORECASE)
BOUNDARY = re.compile(r"^[ \t]*(---|===)[ \t]*$|^###")


def findings(text, *, txt_container=False):
    """Report locations only. A run of odd backslashes escapes the opening bracket."""
    side = "front"
    for line_number, line in enumerate(text.splitlines(), 1):
        boundary = BOUNDARY.match(line)
        if boundary and boundary.group(1) == "---":
            side = "back"
        elif boundary and txt_container:
            side = "front"
        for match in PIC_START.finditer(line):
            start = match.start()
            escape = start
            while escape and line[escape - 1] == "\\":
                escape -= 1
            if (start - escape) % 2 or line.startswith("ID/", match.end()):
                continue
            # TXT line numbers are authoritative (a chapter header is not a card).
            yield dict(code="pic_id_prefix_required", side=side, line=line_number, column=start + 1)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("txt", type=Path)
    args = parser.parse_args(argv)
    try:
        issues = list(findings(args.txt.read_text(encoding="utf-8-sig"), txt_container=True))
    except (OSError, UnicodeError):
        print(json.dumps({"ok": False, "code": "cannot_read_txt"}))
        return 1
    print(json.dumps({"ok": not issues, "findings": issues}))
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
