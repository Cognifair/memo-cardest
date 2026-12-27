# API 正文批次统一入口

同牌组保留原卡、原样复制到新空章时先按[纯复制](pure-copy.md)冻结，仍用 next 查 copy_confirmation → copy_pilot → copy_expand → copy_chapter → delivered，无需视觉计划或新旧视觉回执。下文仅适用于普通正文批次。

待写正文定稿后、首笔试卡写入前，按 [检查平台交接](creator-preview.md#写前交接) 把预载全批的链接交给制作者，核对实际写入是否已由本批任务明确委托。[普通新增](api-workflow.md#普通新增沿用原任务)已有明确任务就继续，不另问批准建章或写卡；需新章但暂无真实 ID 时，先交验过的本地预览，再建章并补正式 API 绑定。

适用于同一牌组、同一原始 journal 的 API v3 批量创建／修改正文。正式开工或接手时先按[统一入口](batch-next.md)带 `--startup` 核对 S0。新批次将 `delivery: openapi` 与实际选择记入同一份 `delivery-route.json`；旧批次直接沿用原冻结文件和台账，缺路线记录时先核对原确认，不补造。每步只读检查：

```text
python -B scripts/mc4.py next --batch "<批次目录>"
```

每完成一步重跑。只核查本地证据和本机检查平台，不请求墨墨 API、不截图、不签收、不清停写标记。JSON 的 `stage`／`missing` 说明当前缺什么，`next.action` 指向一个动作；存在 `next.argv` 时可按参数数组执行。写前检查聊天中已发 `required_message` 的链接，漏发先补。全量回执有效后还有 `handoff`；`stage:preview_ready` 只说明本批平台就绪。任务整体继续走 [任务级交付](creator-preview.md#api-任务级交付)；退出码 2 表示证据冲突或需人工处理。

预览换正式图片 ID 时看[预览转 API 与同稿补图](review-v2.md#断点续审)。`prewrite_resume` 返回缺图卡号与补图命令；保留旧报告，下一次 `next` 加 `--prewrite-report <新报告>`。不因总卡数、缺图或缺观察再次全量截图；看图只处理 `review_queue`。报告截图阶段用 `capture_stats.rendered`、`reused`、`rendered_cards`；回执阶段另报待审数，不能混为一谈。

同批存在 `created-receipts.json` 且有键仍标为待创建时，入口返回 `reconcile_external_creates`。必须先独立 GET 并按 ID、章节、正文核对，保留每章证据，不重发、不补造写前记录。截图中断或门禁失败不得改走直接写入脚本。

- 批次目录用 `visual-plan.json`、`frozen.json`、`journal.json`；门禁维护 `journal.json.g4/`。原始来源保留，Word 转成 PDF 或 OCR 后也不能替换来源类型。先按[试卡门禁](api-pilot-gate.md)对清楚章节、图表选择、题答及原始来源。
- 任何含 `update` 的批次先走[内容验收](content-acceptance.md)。`content_review` 阻断阶段只提供取验收绑定值的命令，不表示可写。旧写前绑定没有内容回执时，不准续写；保留历史，只读盘点。
- 新批次直接走 `prewrite_capture → prewrite_review → prewrite_handoff` 核验全批待写稿。只实看 `review_queue`，每批最多 10 张，回执放 `prewrite-review.json`；用 capture 对应的待写 TXT、计划和报告立即运行 `check_txt_visual.py verify` 归档，再看下一批。队列为空时用当前 `review_binding` 和空 `cards` 生成回执，不重新看图。多报告时用 `--prewrite-report`；按 `next.argv` 生成活平台并把链接交给用户。没有当批写前绑定、稿件变更或平台不可达时不放行；同一稿仅平台退出时保留原视觉证据、重启并重新交接。只读对账和已写回读不依赖写前平台继续在线。
- `pilot_readback → expand → full_readback → handoff`：执行返回的 `reconcile`，按[回读核验](api-visual-gate.md)处理异常。正常卡不重新渲染。默认宽度 375，需要图片传 `--media-manifest`，已有渲染缓存用 `--offline`。明确要求原生客户端才加 `--pilot-review-mode client` 及对应的 `native-pilot-review.json`。
- `eligible_planned_keys` 仅表示当前门禁范围，不代表用户授权或没有其他写入进程。核对原任务是否明确覆盖本批，再使用已检查的 `UploadTask`。试卡写后独立 GET，验收通过才在同一范围内扩量，不重复请示。未知／回读不一致只读对账，不能重发；明确失败也不自动恢复。
- `optional_subset` 可给已独立 GET 的部分卡取证，不改变下一步，不解锁扩量，不签全量回执。仅 `review_mode: legacy` 的旧冻结批次使用原有分段截图命令；不得用旧回执给新版放行。历史无绑定批次、多 journal 修复链、纯移卡和 TXT 仍按各自原流程；不要补造冻结或试卡凭据。
