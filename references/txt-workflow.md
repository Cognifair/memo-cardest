# TXT 路线：MC4 内置能力

只看当前阶段。流程和授权以 [MC4](../SKILL.md) 为准，同一批只初始化一次。命令相对 MC4 根目录，用户文件用绝对路径。

## G0 选路与恢复

- 只检查已有文件：`scripts/txt/cli.py lint <TXT>`；纯用法咨询在用户工作区运行 `guide`。不进正式制卡，不拿咨询教程配未验成稿。
- 新建卡：沿用用户选定的 `txt-manual` 或 `txt-script`；用户明确只交文件时才记 `txt-file` 和 `delivery_evidence`，不额外问导入方式、不访问账户。未选时回到 G0，不默认只交文件。手动由用户操作；脚本交链接后按[本批导入委托](txt/cli-contract.md#普通新增沿用本批导入任务)执行。新建不保留旧卡 ID 和学习进度。
- 原位修改：转[已有卡正文修改](#已有卡正文修改官网-excel)，不走新建。
- 从[统一批次记录](batch-next.md) `delivery-route.json` 继续，按实际阶段逐步补字段。每步运行 `python -B scripts/mc4.py next --batch <目录>`，照 `stage` 和 `next.action` 推进。它只读已有证据，不代签、发链接或授权。旧任务沿用实际记录，缺证据回源，不从成稿倒推。已写入或结果不明时优先独立回读，不重新提交。

## 新建卡：证据约定

| 阶段 | 本批记录及按需参考 |
|---|---|
| S0、G0 | `sync` 记真实结果；`delivery`、`member`、`char_limit`、来源及目标范围按主入口记录，不存密钥。 |
| G1 | `chapter_plan.json` 按[章节确认](chapter-confirmation.md)验证。`style` 记样式来源（单张豁免可记 `single`），`source_review` 记原件、适用页序、图表盘点结论及证据路径。 |
| 审完材料 | `txt_transport` 按成卡选 `plain` 或 `apkg`。仅有扫描源、装饰图、文字或 LaTeX 表格、可复用的真实引用都无需中转。需上传的图片或音频才读[媒体中转](#官网媒体中转不使用-openapi)。未查清不能按无媒体处理。 |
| G2 | `docs.tutuji` 记本次实际查阅日期（YYYY-MM-DD），按主入口留文档记录。 |
| G3 | `design_ref` 记题型规范、冻结模板或真实样卡依据。按 [G4 第 1 步](txt-visual-gate.md)从来源独立写 `visual-plan.json`；生成前用 `check-plan` 检查并保存返回的 `plan_sha256`。 |
| 封装 | 完整读[容器格式](txt/container-format.md)。保留正文、章节映射、顺序及媒体，不擅自纠正知识内容或臆造标签。保存 `final.txt`（中转为 `filled.txt`）。含公式按 [G3.5](formula-cards.md) 实查后在 `formula_checked_sha256` 记对应 TXT 字节哈希。 |

`style` 等字段是决策记录，脚本不证明已读文档或内容正确。`next` 默认读取批次根目录和 `shots/preview-*/report.json`、`review.json`。自定义路径用 `--txt`、`--report`、`--review`；有多个报告须明确指定。窄卡面加相同 `--width`。证据过期时按原稿和适用门禁补证。

## G4 普通文件交付

1. `python -B scripts/txt/cli.py validate <TXT> --member <free|pro>`，常规问答可加 `--require-answer-line`。核对章节、卡数、字数与 warnings。`structure_passed` 仍不可交付。校验失败回到原稿修正，不写替代脚本。
2. 按 [TXT 门禁](txt-visual-gate.md) 执行 `capture`（输出目录 `shots`）→ AI 逐卡实看所有分段、对照原件 → `verify`。修稿只复审变化或缺有效观察的卡。`awaiting_visual_review` 表示继续看图。
3. 按[检查平台交接](creator-preview.md)运行 `scripts/deliver.py txt … --purpose txt-import`。只交文件也用此用途绑定网页粘贴稿。新稿、错批、平台不可达均不放行。
4. `stage=deliver` 且 `delivery_ready=true` 后运行 `python -B scripts/txt/cli.py deliver <TXT> --member <free|pro> --receipt <txt-import-handoff.json>`。核对本次 `final_message` 链接在回复首行，按普通 Markdown 附文件、教程和 GIF，不用代码围栏。用户明确不要教程才加 `--no-guide`。网页只粘贴同批 `web-paste.txt`，不粘贴完整容器。需要按钮细节再读[图解](txt/import-guide.md)。
5. 只交文件到此结束。实际官网操作前读[CLI 契约](txt/cli-contract.md)，核对目标、账号和操作授权。脚本用 `import-txt --commit --receipt`，写后独立导出核对。分别报告提交、正文回读、图片显示和音频播放。

## 官网媒体中转（不使用 OpenAPI）

需要中转时读[操作参考](txt/web-media.md)。缺包或可复用来源时报待打包，不删图、不猜 ID。先验本地媒体投影，交绑定模板和包的 `apkg` 链接，再按本批委托用 `--apkg-receipt … --fill-only` 只中转回填。用完整成稿重走上方 G4；本批已委托脚本导入的，发最终链接后核对账号并导入，不再问批准。明确新建目标时用 `import-txt --create-target --commit` 配合最终回执，禁止先用 `web_deck.py` 单建空牌组。仅交文件且缺真实引用时交正文草稿和独立素材清单，不上传。仅用户明确要求先导入后用 API 补图才读[特殊回填](txt/image-backfill.md)。

## 已有卡正文修改：官网 Excel

沿用 G0 的手动或脚本方式和会员状态，读[Excel 改卡](txt/excel-bulk-edit.md)，不问新建或重切章。原表只读，以 card id 冻结改动和保留项，逐项回源核销。仅换图再读[换图试点](txt/excel-image-replace.md)，试点未验证前不用于业务牌组。对全部改卡执行 G4，交绑定实际 Excel 的 `xlsx-edit` 平台，不交 TXT 教程。确认授权才提交，写后独立导出核对整表。
