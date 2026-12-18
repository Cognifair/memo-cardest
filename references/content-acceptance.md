# 内容验收硬门禁（API 改已有卡）

含 `update` 的整个 API 正文批次适用，单张、修复和续跑也不例外。[纯复制](pure-copy.md)单独核验；普通创建、纯移卡、TXT 沿用现有门禁。通过内容门禁不等于获得写入授权。

## 1. 从原件建清单，先冻结

在 `visual-plan.json` 添加 `content_coverage`，以既有 `sources` 的 ID 为键。按原件顺序清点在任务范围内的每题、段、页、批注和明确要求；段内每个必保留的答案、限定、枚举、讲解分别登记。跨行答案取完整逻辑范围，不按换行判断结束。旧卡是保留字段／差异基线；客户原件或明确更正才是内容依据。不得把上一轮解析 JSON、OCR 导出或候选卡当原件。

每个源单元示例：

```json
{
  "id": "iv",
  "locator": "第 iv 项，原文第 1–2 行",
  "start_line": 1,
  "end_line": 2,
  "excerpt": "iv. 灌溉系统的维护和农作物的防冻： the maintenance of the\nirrigation system and the protection of crops from coldness.",
  "status": "required",
  "requirements": [
    {"id":"iv.answer","kind":"verbatim","card_key":"q4","side":"back","expected":"the maintenance of the irrigation system and the protection of crops from coldness."}
  ]
}
```

- UTF-8 TXT／Markdown 用从 1 开始的闭区间行号，非空行不得漏或重复，`excerpt` 必须覆盖完整行段。Word／PDF 等以原始页、题号、段落或批注定位，独立翻原件核序盘点；脚本不会自动证明这些格式的段落覆盖。
- 无需进入成品的单元填 `status: "excluded"`、`requirements: []` 和 `exclusion_basis`（用户指定范围或明确排除规则及出处）。不能把「没匹配到」改成排除；归属、边界或更正有疑义，先核清，不冻结、不写。
- `verbatim` 要求冻结的完整原文片段在指定位面出现；只归一空白，不靠长度或前缀放行。允许改写或拆成多卡时用 `meaning`，把每个必须保留的要点分开登记，并写清它应在哪个考点的哪张卡上。不可仅登记“答案存在”。章节用 `chapter`，`expected` 为已确认的目标章 ID。章内排序不是 journal 字段；有明确排序要求时，不能拿候选列表顺序冒充实际位置，须先用独立顺序证据核实。没有可靠证据就不要签回执。

## 2. 定稿后回到原件复扫，逐项核销

不能只审生成脚本的产物。重新打开原件，按其结构比对清单：整段有没有漏，段内答案是否完整，必保留讲解是否属于目标考点，排除项有没有依据。逐卡看实际候选内容及旧卡差异：不该动的字段是否不变，是否夹带无依据的新增或错挂。字符串相似度只用于提出候选匹配。任何发现的问题或者未核项都不得签为通过。

运行 `api_batch.py next --batch <目录>` 提供的 `content-evidence` 命令取当前绑定值。保存同目录 `content-review.json`：

```json
{
  "schema": 1,
  "reviewer": "实际执行复核者",
  "plan_sha256": "<content-evidence 输出>",
  "candidate_sha256": "<content-evidence 输出>",
  "source_units": {
    "iv": {"verdict":"required","observation":"复查原件第 iv 项，下一条从 v. 开始；续行和尾句均已登记。"}
  },
  "requirements": {
    "iv.answer": {"verdict":"pass","card_key":"q4","observation":"背面完整拼接两行，到 coldness. 结束，未带入下一条。"}
  },
  "cards": {
    "q4": {"verdict":"pass","observation":"题面不变；仅补齐背面英文答案续行，无新增讲解。"}
  }
}
```

源单元须全部有对应记录，`verdict` 与其真实处理结果一致。每个要求须有具体核验观察；`meaning` 另填候选卡实际出现的 `observed_text`，并在观察里说明语义为何保留、讲解为何属于该考点。`cards` 逐张写候选与基线的差异及是否有错挂、未授权改动，不能只验新增字段。脚本校验锚点和证据绑定，不等同于模型或人工审核者的语义判断；不得照模板编观察或使用全批通用的“已检查”。

`stage` 检查全批候选、冻结清单和回执，任一不符不生成绑定。写入执行器每次 `begin` 重查绑定；缺失、修改原件／清单／回执或改变候选后旧回执不能用。失败时保留原证据，完成复核后再走试卡，不能改标记、沿用旧回执或以小批、裸 API 绕过。已有写入历史时只读盘点，不能补造写前证据或重发。
