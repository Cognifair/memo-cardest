"""Prepare a chat handoff only for the exact TXT and live MC4 G4 preview."""
import argparse
import json
from pathlib import Path
import sys

from card_limits import limits_for
from creator_handoff import require_txt_receipt, sha
from import_guide import main as print_guide
from lint_txt import lint_text
from web_media import SLOT, has_local_media


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--member", choices=("pro", "free"), default="free")
    parser.add_argument("--require-answer-line", action="store_true")
    parser.add_argument("--no-guide", action="store_true")
    args = parser.parse_args(argv)
    try:
        raw = args.path.read_bytes()
        limits = limits_for(args.member)
        report = lint_text(raw.decode("utf-8"), args.require_answer_line, limits["hard"], limits["soft"])
        if not report["ok"]:
            raise ValueError(json.dumps(report["errors"], ensure_ascii=False))
        text = raw.decode("utf-8-sig")
        if SLOT.search(text) or has_local_media(text):
            raise ValueError("媒体占位稿不可作为最终 TXT 交付")
        url, _ = require_txt_receipt(args.receipt, txt_sha=sha(raw), count=report["card_count"])
        if args.path.read_bytes() != raw:
            raise ValueError("核对期间 TXT 已变化")
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"交付未就绪：{error}", file=sys.stderr)
        return 1

    print(f"[打开检查平台]({url})\n")
    print(f"完整 TXT：[{args.path.name}](<{args.path.resolve().as_posix()}>)  ")
    paste = args.receipt.resolve().with_name("web-paste.txt")
    print(f"网页粘贴稿：[web-paste.txt](<{paste.as_posix()}>)\n")
    print(f"结构检查：{report['chapter_count']} 章 / {report['card_count']} 卡，"
          f"{len(report['warnings'])} 条提醒。单卡最长 {report['max_card_length']}，"
          f"本次 {args.member} 硬上限 {limits['hard']}，软提醒 {limits['soft']}。")
    if args.no_guide:
        print("按要求省略导入教程。")
    else:
        print()
        if print_guide(args.path.resolve().parent) != 0:
            return 1
        print("\n交付自检：导入教程已附")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
