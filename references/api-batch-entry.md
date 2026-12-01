# API 正文批次统一入口

待写正文定稿、准备正式批量写入时，先按 [检查平台交接](creator-preview.md) 把预载全批的链接交给制作者；不要等到写后回读才展示。

适用于同一牌组、同一原始 journal 的 API v3 批量创建／修改正文。新开批次或接手其他 Agent 时先查：

```text
python -B scripts/api_batch.py next --batch "<批次目录>"
```

每完成一步重跑。只核查本地证据和本机检查平台，不请求墨墨 API、不截图、不签收、不清停写标记。JSON 的 `stage`／`missing` 说明当前缺什么，`next.action` 指向一个动作；存在 `next.argv` 时可按参数数组执行。全量回执有效后还有 `handoff`；`status:batch_complete`／`stage:delivered` 只表示本批已交接。任务整体继续走 [任务级交付](creator-preview.md#api-任务级交付)；退出码 2 表示证据冲突或需人工处理。

- 批次目录用 `visual-plan.json`、`frozen.json`、`journal.json`；门禁维护 `journal.json.g4/`。原始来源保留，Word 转成 PDF 或 OCR 后也不能替换来源类型。先按[试卡门禁](api-pilot-gate.md)对清楚章节、图表选择、题答及原始来源。
- 看图回执分别存为 `pilot-review.json`、`native-pilot-review.json`、`full-review.json`。默认识别推荐输出目录中唯一的报告；多个时明确传 `--pilot-report`／`--visual-report`，不自动选“最新”。回读取证 TXT 默认为正式报告上两级的 `readback-evidence.txt`，也可用 `--visual-txt` 指定。旧正式报告若无采集时绑定证据，重新 capture，勿手工补造。保留旧报告；修复后使用新报告。默认宽度 375，可显式传 `--width`；图片加 `--media-manifest`，明确使用已缓存官网组件时加 `--offline`。参数只影响建议的本地取证命令。
- 写后试卡默认走检查平台：`preview_capture → preview_review → record_preview → expand`。实看回执存为 `preview-pilot-review.json`；从 `review_queue` 打开每张 PNG，`review_binding` 给回执哈希。多个写后试卡报告用 `--preview-report` 选本次报告。要验真实墨墨时，每次入口加 `--pilot-review-mode client`。两条路线分别登记，不把检查平台写成真实客户端。
- `eligible_planned_keys` 仅表示当前门禁范围，不代表用户授权或没有其他写入进程。写前要有明确授权，并使用已检查的 `UploadTask`；试卡写后独立 GET，指定路线验收通过才扩量。未知／回读不一致只读对账，不能重发；明确失败也不自动恢复。
- `optional_subset` 可给已独立 GET 的部分卡取证，不改变下一步，不解锁扩量，不签全量回执。全部写入且独立 GET 后才走[正式视觉门禁](api-visual-gate.md)逐卡看图。历史无绑定批次、多 journal 修复链、纯移卡和 TXT 仍按各自原流程；不要补造冻结或试卡凭据。
