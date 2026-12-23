"""Read a native Markji bulk-edit export and replace only selected card content cells."""
from dataclasses import dataclass
from io import BytesIO
import json
import re
from xml.etree import ElementTree as ET
from xml.parsers import expat
from xml.sax.saxutils import escape
from zipfile import BadZipFile, ZipFile

from card_limits import limits_for, utf16_length
from lint_txt import lint_text
from web_media import SLOT, has_local_media


MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
SHEET = "xl/worksheets/sheet1.xml"
HEADERS = ("card id", "chapter name", "card content")
MAX_BYTES = 100 * 1024 * 1024
CARD_ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
XSTRING = re.compile(r"_x([0-9A-Fa-f]{4})_")
MEDIA = re.compile(r"\[(?:Pic|Audio)#[^\[\]\r\n]*\]")
PREVIEW_CHAPTER = "Excel 待改卡"


def need(condition, message):
    if not condition:
        raise ValueError(message)


def q(name):
    return f"{{{MAIN}}}{name}"


@dataclass(frozen=True)
class Card:
    card_id: str
    chapter: str
    content: str


def xml(raw):
    # The official export uses UTF-8 OOXML and no document types.
    decoded = raw.decode("utf-8-sig")
    need("<!DOCTYPE" not in decoded and "<!ENTITY" not in decoded, "不接受含 DTD 的 Excel XML。")
    return ET.fromstring(raw)


def members(book):
    infos = book.infolist()
    names = {info.filename for info in infos}
    need(len(names) == len(infos) and sum(i.file_size for i in infos) <= MAX_BYTES,
         "Excel 有重复部件或展开体积超过 100 MB。")
    need(all(not name.startswith(("xl/externalLinks/", "xl/embeddings/"))
             and "vbaproject" not in name.lower() for name in names), "不接受包含宏或外部工作簿对象的 Excel。")
    return infos


def read_text_cell(cell):
    need(cell.get("t") == "str" and [node.tag for node in cell] == [q("v")] and len(cell[0]) == 0,
         f"Excel {cell.get('r')} 不是官网原样导出的文字单元格（不接受公式或另存后的结构）。")
    # OOXML escapes literal _xHHHH_ tokens, e.g. _x005F_x000D_. Decode once.
    text = XSTRING.sub(lambda match: chr(int(match[1], 16)), cell[0].text or "")
    return text.encode("utf-16-le", errors="surrogatepass").decode("utf-16-le")


def read_book(data):
    need(0 < len(data) <= MAX_BYTES, "Excel 为空或文件超过 100 MB。")
    try:
        with ZipFile(BytesIO(data)) as book:
            members(book)
            sheets = xml(book.read("xl/workbook.xml")).find(q("sheets"))
            need(sheets is not None and len(sheets) == 1 and sheets[0].get("name") == "数据列表"
                 and sheets[0].get("state", "visible") == "visible", "官网 Excel 应只包含「数据列表」工作表。")
            sheet_id = sheets[0].get(f"{{{REL}}}id")
            rels = xml(book.read("xl/_rels/workbook.xml.rels"))
            targets = [link for link in rels.findall(f"{{{PKG_REL}}}Relationship")
                       if link.get("Id") == sheet_id and link.get("Type") == f"{REL}/worksheet"]
            need(len(targets) == 1 and targets[0].get("TargetMode", "Internal") == "Internal"
                 and targets[0].get("Target") in ("worksheets/sheet1.xml", "/" + SHEET),
                 "无法确认官网 Excel 数据工作表的唯一位置。")
            raw = book.read(SHEET)
            sheet = xml(raw)
    except (BadZipFile, KeyError, ET.ParseError, UnicodeError, RuntimeError) as exc:
        raise ValueError("无法读取官网原始 .xlsx；请重新从「批量修改 → Excel 导出」下载。") from exc
    body = sheet.find(q("sheetData"))
    need(body is not None and body.tag == q("sheetData") and len(body) >= 1, "Excel 缺少官网数据表头。")
    cards, seen = [], set()
    for i, row in enumerate(body, 1):
        need(row.tag == q("row") and row.get("r") == str(i)
             and all(cell.tag == q("c") for cell in row) and [cell.get("r") for cell in row] == [f"{c}{i}" for c in "ABC"],
             f"Excel 第 {i} 行不是官网原始 A/B/C 结构；不能排序、增删行列或另存原件。")
        values = tuple(map(read_text_cell, row))
        if i == 1:
            need(values == HEADERS, "不是官网批量修改的表头（card id / chapter name / card content）。")
            continue
        card_id, chapter, text = values
        need(CARD_ID.fullmatch(card_id) and card_id not in seen,
             f"Excel 第 {i} 行卡 ID 无效或重复。")
        seen.add(card_id)
        cards.append(Card(card_id, chapter, text))
    return cards, raw


def cell_values(xml_bytes, wanted):
    """Index literal <v> payloads; keeping non-content XML bytes exactly as exported."""
    parser = expat.ParserCreate(namespace_separator=" ")
    stack, starts, spans = [], {}, {}
    prefix = [f"{MAIN} {name}" for name in ("worksheet", "sheetData", "row", "c")]
    value_path = [*prefix, f"{MAIN} v"]
    current = None

    def start(name, attrs):
        nonlocal current
        stack.append(name)
        if stack == prefix:
            current = attrs.get("r")
        if stack == value_path and current in wanted:
            pos = xml_bytes.index(b">", parser.CurrentByteIndex) + 1
            need(xml_bytes[pos - 2:pos - 1] != b"/", "不修改官网导出的自闭合空正文；请核对原卡。")
            starts[current] = pos

    def end(_name):
        if stack == value_path and current in starts:
            spans[current] = (starts.pop(current), parser.CurrentByteIndex)
        stack.pop()

    parser.StartElementHandler, parser.EndElementHandler = start, end
    parser.Parse(xml_bytes, True)
    need(spans.keys() == wanted, "无法唯一定位全部待改正文单元格。")
    return spans


def encode_text(text):
    # Store literal text, including leading '=', never an Excel formula.
    return escape(XSTRING.sub(lambda match: "_x005F_" + match[0][1:], text)).encode("utf-8")


def validate_content(key, before, after, cap):
    need(after != before and bool(after.strip()) and utf16_length(after) <= cap,
         f"{key} 未改、正文为空或超出 {cap} 个 UTF-16 单元。")
    need(not re.search(r"[\x00-\x08\x0b-\x1f\ufffe\uffff]", after),
         f"{key} 含不支持的控制字符（换行请用 LF）。")
    need(not has_local_media(after) and not SLOT.search(after), f"{key} 含本地媒体占位符；不能上传。")
    # The local renderer uses TXT as an exact card-body projection, not the upload artifact.
    need(not re.search(r"(?m)^[ \t]*(?:===|###[ \t].*)[ \t]*$", after),
         f"{key} 含会改变检查平台卡片边界的容器行，不能验收。")


def parse_changes(data, baseline, member):
    need(isinstance(data, dict) and set(data) == {"schema", "edits"} and type(data["schema"]) is int
         and data["schema"] == 1 and isinstance(data["edits"], list) and data["edits"],
         "修改清单须为 schema: 1 与非空 edits 列表。")
    indexed = {card.card_id: card for card in baseline}
    replacements = {}
    cap = limits_for(member)["hard"]
    for edit in data["edits"]:
        need(isinstance(edit, dict) and set(edit) == {"card_id", "before", "after"}
             and all(isinstance(val, str) for val in edit.values()), "每项须指定 card_id、before 和 after 文字。")
        key, before, after = edit["card_id"], edit["before"], edit["after"]
        need(key in indexed and key not in replacements, "修改清单有未知或重复的卡 ID。")
        need(indexed[key].content == before, f"{key} 的 before 与原导出正文不一致。")
        validate_content(key, before, after, cap)
        need(sorted(MEDIA.findall(before)) == sorted(MEDIA.findall(after)),
             f"{key} 的真实媒体引用发生变化；正文模式仅保留原媒体。")
        replacements[key] = after
    return replacements


def build(original, edits, member):
    cards, source_xml = read_book(original)
    return replace_contents(original, source_xml, cards, parse_changes(edits, cards, member))


def replace_contents(original, source_xml, cards, by_id):
    """Patch already-validated replacements without serializing unrelated Excel XML."""
    replacements = {f"C{i}": encode_text(by_id[card.card_id])
                    for i, card in enumerate(cards, 2) if card.card_id in by_id}
    spans = cell_values(source_xml, replacements.keys())
    chunks, cursor = [], 0
    for address, (start, end) in sorted(spans.items(), key=lambda item: item[1]):
        chunks.extend((source_xml[cursor:start], replacements[address]))
        cursor = end
    chunks.append(source_xml[cursor:])
    out = BytesIO()
    with ZipFile(BytesIO(original)) as source, ZipFile(out, "w") as dest:
        dest.comment = source.comment
        for entry in members(source):
            dest.writestr(entry, b"".join(chunks) if entry.filename == SHEET else source.read(entry))
    final = out.getvalue()
    result, _ = read_book(final)
    expected = [Card(c.card_id, c.chapter, by_id.get(c.card_id, c.content)) for c in cards]
    need(result == expected, "保存后的 Excel 未保持原卡 ID、章节、顺序或预期正文。")
    return final, cards, result


def projection(name, before, after, member):
    changed = [new for old, new in zip(before, after, strict=True) if old.content != new.content]
    text = (f"牌组名称：{name}\n牌组简介：\n\n### {PREVIEW_CHAPTER}\n"
            + "".join(f"{card.content}\n===\n" for card in changed))
    out = text.encode("utf-8")
    limits = limits_for(member)
    lint = lint_text(text, char_limit=limits["hard"], warn_limit=limits["soft"])
    need(lint["ok"] and lint["card_count"] == len(changed) and lint["deck_name"] == name,
         "改稿无法用现有检查平台完整、逐卡渲染；未生成上传批次。")
    return out, changed, lint["warnings"]


def json_data(raw):
    def unique(items):
        obj = dict(items)
        need(len(obj) == len(items), "不接受有重复字段的 JSON。")
        return obj
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)


def json_read(path):
    return json_data(path.read_bytes())


def json_write(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
