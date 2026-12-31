"""Local Markji syntax experiments; no delivery or review state."""
import argparse
import html
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("txt", type=Path)
    parser.add_argument("--serve", action="store_true", help="Open interactive localhost server after capture")
    parser.add_argument("--offline", action="store_true", help="Only use cached renderer")
    args = parser.parse_args()
    data = args.txt.read_bytes()
    if not data.decode("utf-8-sig").strip():
        parser.error("Empty experiment")
    root = Path(tempfile.mkdtemp(prefix="playground-", dir=args.txt.resolve().parent))
    source = root / "experiment.txt"
    source.write_bytes(data)
    renderer = Path(__file__).resolve().parent / "markji-preview" / "markji-preview.cjs"
    cmd = ["node", str(renderer), str(source)]
    flags = ["--offline"] if args.offline else []
    page = ['<!doctype html><meta charset="utf-8"><title>墨墨语法实验</title>',
            '<style>body{font:16px system-ui;margin:2em;background:#eee}img{display:block;margin:1em 0}</style>',
            '<h1>墨墨语法实验</h1>官网渲染器快照，按卡面宽度对照。请打开图片检查实际效果。']
    result = {"review": "Open every PNG before judging layout", "views": []}
    for width in (900, 375):
        run = subprocess.run(cmd + [str(root / str(width)), "--all", "--width", str(width)] + flags,
                             stdout=subprocess.PIPE, encoding="utf-8", check=True)
        info = json.loads(run.stdout.strip().splitlines()[-1])
        report = json.loads(Path(info["report"]).read_text(encoding="utf-8"))
        shots = info.get("screenshots") or []
        if not shots or len(shots) != info["cards"] or not all(s["complete"] and s["files"] for s in shots):
            raise RuntimeError("Incomplete capture: " + info["report"])
        view = {k: info.get(k) for k in ("origin", "report", "screenshots", "previewUpdate", "fallbackReason")}
        view.update(width=width, findings=report.get("findings", []))
        result["views"].append(view)
        page.append(f'<h2>{width}px</h2><pre>{html.escape(json.dumps(view["findings"], ensure_ascii=False))}</pre>')
        for shot in shots:
            for name in shot["files"]:
                path = Path(name)
                if not path.is_file():
                    raise FileNotFoundError(name)
                page.append(f'<img alt="卡 {shot["card"]}" src="{html.escape(path.resolve().relative_to(root).as_posix())}">')
    index = root / "index.html"
    index.write_text("\n".join(page), encoding="utf-8")
    result["preview"] = index.as_uri()
    print(json.dumps(result, ensure_ascii=False), flush=True)
    if args.serve:
        subprocess.run(cmd + [str(root / "live"), "--serve"] + flags, check=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
