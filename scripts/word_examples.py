"""Source inventory for vocabulary tasks; never infer consent from style."""
import re


def inventory(data, count=None):
    info = data.get("word_examples")
    if info is None and data.get("kind") != "word":
        return {}
    if not isinstance(info, dict) or not isinstance(info.get("items"), list):
        raise ValueError("单词卡先按来源登记 word_examples，确无例句也记 0。")
    items = info["items"]
    if type(info.get("count")) is not int or info["count"] != len(items):
        raise ValueError("例句盘点数量与逐条记录不符。")
    result = {}
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("例句记录无效。")
        n, en, zh = item.get("card"), item.get("english"), item.get("chinese")
        if type(n) is not int or n < 1 or (count is not None and n > count) or not isinstance(en, str) or not en.strip():
            raise ValueError("例句缺少原文或卡号无效。")
        if not zh:
            choice = info.get("choice")
            if choice not in ("translate", "english", "omit", "auto") or not str(info.get("evidence") or "").strip():
                raise ValueError("缺译例句整批单独问一次：① AI 补译 ② 只保留英文 ③ 省略缺译项。记录选择和依据，未答暂缓；整项 AUTO 保留英文。")
            if choice == "omit":
                continue
            if choice == "translate":
                zh = item.get("translation")
                if not zh and count is None:
                    zh = None  # translation may be drafted after intake
                elif not zh:
                    raise ValueError(f"第 {n} 张缺少已约定的补译。")
        if zh and (not isinstance(zh, str) or not re.search(r"[\u3400-\u9fff]", zh)):
            raise ValueError(f"第 {n} 张例句中文无效。")
        result.setdefault(n, []).extend([en, zh] if zh else [en])
    return result


def check_back(expected, text):
    plain = re.sub(r"\[T#[^#\]\n]+#([^\[\]]*)\]", r"\1", text)
    plain = " ".join(plain.split())
    for value in expected:
        _, found, plain = plain.partition(" ".join(value.split()))
        if not found:
            raise ValueError("卡背缺少约定例句或译文，或顺序、归属不符。")
