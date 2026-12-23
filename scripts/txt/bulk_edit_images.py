"""Swap designated native Pic tags in an existing card, using numbered APKG exports."""
import json
import re

from bulk_edit_xlsx import need, read_book, replace_contents, validate_content
from card_limits import limits_for
from creator_handoff import sha
from web_media import BUILTIN, EXCEL_RELAY_PREFIX, LOCAL_MEDIA, TAG, excel_relay_target_sha, media_refs


PIC = re.compile(r"\[Pic#[^\[\]\r\n]*\]")


def picture_id(text):
    match = TAG.fullmatch(text) if PIC.fullmatch(text) else None
    ids = re.findall(r"(?:^|,)ID/([^,\s#\[\]]+)(?=,|$)", match[2]) if match else []
    need(len(ids) == 1 and not ids[0].startswith(LOCAL_MEDIA),
         "换图只能使用有唯一真实 ID 的完整原生 Pic 标签。")
    return ids[0]


def picture_matches(text):
    for match in PIC.finditer(text):
        start = i = match.start()
        while i > 0 and text[i - 1] == "\\":
            i -= 1
        if (start - i) % 2 == 0:
            yield match


def select(request, cards):
    need(isinstance(request, dict) and set(request) == {"schema", "replacements"}
         and type(request["schema"]) is int and request["schema"] == 1
         and isinstance(request["replacements"], list) and request["replacements"],
         "换图清单须为 schema: 1 与非空 replacements 列表。")
    bodies = {c.card_id: c.content for c in cards}
    occurrences, selected = {}, {}
    for row in request["replacements"]:
        need(isinstance(row, dict) and set(row) == {"card_id", "picture", "before", "slot"},
             "每处换图须指定 card_id、第几张图 picture、旧标签 before、新图编号 slot。")
        key, index, old, slot = (row[k] for k in ("card_id", "picture", "before", "slot"))
        need(isinstance(key, str) and key in bodies and type(index) is int and index > 0
             and isinstance(old, str) and isinstance(slot, str) and slot.startswith("IMG_")
             and BUILTIN.fullmatch(slot), "换图清单的卡 ID、图序或 IMG_ 编号无效。")
        if key not in occurrences:
            occurrences[key] = list(picture_matches(bodies[key]))
            selected[key] = {}
        matches = occurrences[key]
        need(index not in selected[key], f"{key} 第 {index} 张图片被重复指定。")
        need(index <= len(matches) and matches[index - 1][0] == old,
             f"{key} 第 {index} 张图不存在或旧引用和原导出不一致。")
        need(old == f"[Pic#ID/{picture_id(old)}#]",
             f"{key} 第 {index} 张图带额外参数或内嵌内容；本试点不替换这类标签。")
        selected[key][index] = (matches[index - 1], slot)
    return selected


def slots(selected):
    return sorted({slot for per_card in selected.values() for _, slot in per_card.values()})


def relay_template(selected, plan):
    # The APKG preview only contains new media and their markers, never business card content.
    target = plan["target"]
    plan_sha = sha(json.dumps(plan, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode("ascii"))
    target_sha = excel_relay_target_sha(target["editor_url"], target["account_sha256"])
    return (f"牌组名称：{target['name']}\n{EXCEL_RELAY_PREFIX}{plan_sha} {target_sha}\n\n"
            "### Excel 换图中转\n" + "".join(
        f"{slot}\n---\n{{{{{slot}}}}}\n===\n" for slot in slots(selected))).encode("utf-8")


def export_refs(exports, expected):
    need(bool(exports), "缺少中转牌组保留语法的 TXT 导出。")
    refs = {}
    for data in exports:
        parsed = media_refs(data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n"))
        need(not (refs.keys() & parsed.keys()), "不同中转导出有重复的图片编号。")
        refs.update(parsed)
    need(refs.keys() == set(expected), "中转导出的编号有缺失或多余；须与本批换图清单完全相同。")
    for pic in refs.values():
        picture_id(pic)
    return refs


def build(original, request, exports, member):
    cards, source_xml = read_book(original)
    selected = select(request, cards)
    refs = export_refs(exports, slots(selected))
    changed = {}
    cap = limits_for(member)["hard"]
    for card in cards:
        if card.card_id not in selected:
            continue
        before = card.content
        chunks, offset = [], 0
        for _, (pic, slot) in sorted(selected[card.card_id].items()):
            new = refs[slot]
            need(picture_id(new) != picture_id(pic[0]),
                 f"{card.card_id} 对应 {slot} 的新旧图片 ID 相同。")
            chunks.extend((before[offset:pic.start()], new))
            offset = pic.end()
        after = "".join([*chunks, before[offset:]])
        validate_content(card.card_id, before, after, cap)
        changed[card.card_id] = after
    return replace_contents(original, source_xml, cards, changed)
