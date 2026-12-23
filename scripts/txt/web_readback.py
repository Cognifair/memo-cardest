"""Exact website export comparison. No browser or write operations here."""
import json
from pathlib import Path
import re
from uuid import uuid4

from creator_handoff import missing_visual, sha
from web_media import card_bodies


class Export(list):
    """Keep chapter information alongside the existing list of raw card bodies."""
    def __init__(self, payload):
        super().__init__(card_bodies(payload))
        self.chapters = []
        chapter = None
        for part in re.split(r"(?m)(^###[ \t]+[^\n]+$)", payload):
            if part.startswith("###"):
                chapter = part[3:].strip()
            else:
                self.chapters.extend([chapter] * len(card_bodies(part)))
        if len(self.chapters) != len(self):
            raise ValueError("回读章节投影不完整")


def txt_result(before, after, batch):
    n = len(batch)
    # Identify an insertion by the unchanged baseline, not by fuzzy text matching.
    if len(after) != len(before) + n or not n:
        return dict(verified=False, reason="count", visual_keys=[]), {}
    left, right = 0, len(before)
    while left < len(before) and before[left] == after[left]:
        left += 1
    while right and before[right-1] == after[right+n-1]:
        right -= 1
    positions = range(right, left+1)
    exact = [i for i in positions if after[i:i+n] == batch]
    if len(exact or positions) != 1:
        return dict(verified=False, reason="ambiguous", visual_keys=[]), {}
    start = (exact or positions)[0]
    if isinstance(before, Export) and isinstance(after, Export):
        if after.chapters[:start] + after.chapters[start+n:] != before.chapters:
            return dict(verified=False, reason="baseline_chapters", visual_keys=[]), {}
    changed = {}
    for offset, body in enumerate(batch):
        i = offset + start
        chapter = batch.chapters[offset] if isinstance(batch, Export) else None
        if body != after[i] or (chapter and (not isinstance(after, Export) or chapter != after.chapters[i])):
            changed[str(offset+1)] = after[i]
    return dict(verified=not changed, count=n, matched=n-len(changed), visual_keys=list(changed),
                start=start, reason="different" if changed else "matched"), changed


def persist(receipt, route, report, actual, changes, fallback=None):
    """Keep only an export digest and the actual bodies needed for targeted inspection."""
    stamp = {}
    if receipt and Path(receipt).is_file():
        stamp = json.loads(Path(receipt).read_text(encoding="utf-8-sig"))
    ref = stamp.get("visual_receipt")
    if ref:
        base = Path(ref["root"])
        if (ref["sha256"] != stamp["proof_sha256"] or
                sha((base / "receipts" / ref["sha256"]).read_bytes()) != ref["sha256"]):
            raise ValueError("写前证据已变化，需只读核对。")
    elif fallback:
        base = Path(fallback).resolve().parent / "reviews" / Path(fallback).name
    else:
        return None  # Legacy caller without an evidence location.
    folder = base / "readbacks" / uuid4().hex[:16]
    folder.mkdir(parents=True, exist_ok=False)
    outcome = dict(schema=2, route=route, prewrite_sha256=stamp.get("proof_sha256"),
                   export_sha256=sha(json.dumps(actual, ensure_ascii=False).encode()),
                   client_preview="not_checked", **report)
    path = folder / "comparison.json"
    path.write_text(json.dumps(outcome, ensure_ascii=False, indent=2), encoding="utf-8")
    if changes:
        cards = []
        for i, (key, body) in enumerate(changes.items(), 1):
            if re.search(r"(?m)^(?:[ \t]*===[ \t]*|[ \t]*###.*)$", body):
                raise ValueError("回读正文与取证容器冲突，请核对原始导出。")
            sides = re.split(r"(?m)^[ \t]*---[ \t]*$", body)
            cards.append(dict(card=i, key=key, chapter="异常回读", source_ref=f"{route} 独立回读 {key}",
                              front=[sides[0]], back=sides[1:]))
        projection = "牌组名称：异常回读\n牌组简介：仅诊断\n### 异常回读\n" + "\n===\n".join(changes.values()) + "\n===\n"
        (folder / "exceptions.txt").write_text(projection, encoding="utf-8")
        plan = dict(schema=1, cards=cards, diagnostic_only=True, readback_sha256=sha(path.read_bytes()))
        (folder / "plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    return str(path)
