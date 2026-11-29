#!/usr/bin/env python3
"""Fetch the official Markji update log (public, no login).

The /setting/logs page is a SPA; the content comes from this public endpoint:
    https://www.markji.com/api/v1/system/update_logs

Usage:
    python -B fetch_markji_update_logs.py --out references/official-update-logs.md
    python -B fetch_markji_update_logs.py --head 40
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

URL = "https://www.markji.com/api/v1/system/update_logs"


def fetch() -> str:
    request = urllib.request.Request(
        URL,
        headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        raw = response.read()
    payload = json.loads(raw.decode("utf-8"))
    value = (payload.get("data") or {}).get("value")
    if not isinstance(value, str) or not value.strip():
        raise RuntimeError("official update log returned no data.value")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch Markji's official update log")
    parser.add_argument("--out", help="write the full Markdown log to this path")
    parser.add_argument("--head", type=int, default=0, help="print the first N lines")
    args = parser.parse_args()
    text = fetch()
    if args.out:
        out = Path(args.out).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {out} ({len(text)} chars)", file=sys.stderr)
    if args.head:
        print("\n".join(text.splitlines()[: args.head]))
    elif not args.out:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
