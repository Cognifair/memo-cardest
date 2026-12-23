#!/usr/bin/env python3
"""Print the TXT import tutorial; copy the GIF into the current workspace for preview."""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GIF = ROOT / "references" / "txt" / "assets" / "import-flow-36b59d.gif"
PASTE_STEP = (
    "3. 网页粘贴：如有同批视觉验收通过的 `web-paste.txt`，请粘贴该稿；"
    "不要粘贴含牌组头的完整 TXT 文件。保持 ### / === / --- 默认，先核对预览，再点「导入」。"
)


def main(directory=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if not GIF.is_file():
        print(f"GIF missing: {GIF.as_posix()}", file=sys.stderr)
        return 1
    try:
        preview = (directory or Path.cwd()) / "memo-txt-import.gif"
        shutil.copyfile(GIF, preview)
        link = f"<{preview.as_posix()}>" if directory else preview.name
    except OSError as exc:
        print(f"GIF preview copy failed: {exc}", file=sys.stderr)
        link = GIF.as_posix()

    print("## 导入教程")
    print()
    print("导入方式（电脑版 Markji）：")
    print("1. 打开制卡桌面，进入目标牌组")
    print("2. 右上角「批量制卡」→「从文本导入」")
    print(PASTE_STEP)
    print()
    print(f"![TXT 导入流程]({link})")
    print()
    print("平台单卡正文上限：专业版 5000 / 非专业版 2000 字符；建议控制在 4500 / 1800 字符内。")
    print("整份牌组的 TXT 导入没有总量限制，可以一次导入。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
