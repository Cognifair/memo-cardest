"""The next user question for an unselected delivery route; never infer an answer."""

WEBSITE_LABELS = ("进入网站自动交付", "进入网站手动交付")


def route_question(member):
    if member not in ("pro", "free"):
        header, key, question = "会员状态", "membership", "您的墨墨记忆卡账号是专业版吗？"
        options = (
            ("是", "可使用墨墨官方推荐路径交付，功能全面，便捷高效；单卡上限 4500 字符"),
            ("否", "通过进入墨墨网站导入，可选手动与自动；单卡上限 1800 字符"),
        )
    else:
        header, key, question = "导入方式", "delivery", "您想用哪种导入卡片的方式？"
        auto, manual = WEBSITE_LABELS
        options = (
            ("墨墨官方途径（推荐）", "功能最全面，最便捷"),
            (auto + "（卡片大于1000时推荐）", "导入速度极快，大批量卡片推荐，需安装 Chrome 浏览器"),
            (manual + "（卡片大于1000时推荐）", "导入速度极快，大批量卡片推荐"),
        ) if member == "pro" else (
            (auto, "需安装 Chrome 浏览器"),
            (manual, "需电脑或安卓手机"),
        )
    return dict(header=header, id=key, question=question,
                options=[dict(label=label, description=description) for label, description in options])


def missing_file_only_evidence(route):
    # The caller verifies the quote against the conversation; this just rejects a bare default.
    evidence = route.get("delivery_evidence")
    return route.get("delivery") == "txt-file" and not (isinstance(evidence, str) and evidence.strip())
