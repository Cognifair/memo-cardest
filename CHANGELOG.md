# 变更记录

遵循语义化版本：修 bug → patch，新增能力 → minor，改变契约 → major。每个版本的说明同时用于 Git tag 与 GitHub Release。

## v4.1.10 — 2026-12-31

影响面：memo-cardest(SKILL.md, README.md, agents/openai.yaml, companion.json, references/visual-playground.md, references/auto-update.md, references/capability-map.md, references/card-intake.md, references/credentials.md, references/folio-order.md, references/satellites.md, references/source-preflight.md, references/task-routing.md, references/txt-visual-gate.md, scripts/use_source.py, scripts/secret_resolver.py, scripts/windows/refresh-preview-task.ps1, tests, version.json)

### 新增

- 视觉实验入口：最小 TXT 走 playground.py/检查平台看图，用于不确定的语法、样式、公式与跨屏布局；不建正式批次、不写卡，不替代 G4。
- 官网预览更新提醒/后台同步边界与来源/凭证定位更新。

### 变更

- OCR 支链接更名：memo-mineruocr → memo-ocr，引用与路由同步；旧名兼容提示。
- 源材料、任务路由、行为评测和预览任务脚本同步；未验项不冒充通过。

## v4.1.8 — 2026-12-29

影响面：memo-cardest(SKILL.md, README.md, agents/openai.yaml, references/card-delivery.md, references/txt/cli-contract.md, references/txt/web-media.md, references/txt-workflow.md, references/batch-next.md, references/auto-mode.md, scripts/txt_batch.py, scripts/txt/import_txt.py, scripts/txt/web_batch.py, tests, version.json)

### 变更

- TXT 脚本普通新增沿用本批导入任务，不另问中转、建章或最终导入批准；仍必须先确认账号并核对 UID。
- 原位改卡仅换已有图时按原位换图规则；新卡需媒体才走 APKG 中转，回填后重新验收。
- 交付/批次入口与 TXT 回归测试同步；未验或账号未确认不写入。
## v4.1.7 — 2026-12-28

影响面：memo-cardest(SKILL.md, README.md, agents/openai.yaml, references/card-intake.md, references/api-workflow.md, references/card-delivery.md, references/review-v2.md, references/txt/*, scripts/mc4.py, scripts/api_batch.py, scripts/capture_reuse.py, scripts/deliver.py, scripts/readback_gate.py, scripts/review_ledger.py, scripts/txt/login_handoff.py, scripts/txt_batch.py, scripts/markji-preview/markji-preview.cjs, tests, version.json)

### 变更

- G0 路线顺序：做记忆卡且未选交付方式时，先确认会员，再单独问 import 选项；已选路线不重问，只交文件不问导入/不读凭证。
- G1 样式选择先发模版库预览；实际导入且目标未定时，OpenAPI 只问牌组名称，仅网站导入提供新建牌组；切章确认后才生成。
- G4 OpenAPI 普通新增沿用明确的本批导入任务，不另问批准建章/写卡；TXT 脚本仍先确认账号并分阶段授权。
- 审核/回读/账号边界与回归测试同步更新；未验或账号未确认不写入。
## v4.1.0 — 2026-12-25

影响面：memo-cardest(SKILL.md, README.md, agents/openai.yaml, references/card-delivery.md, references/txt-workflow.md, references/txt/cli-contract.md, references/txt/web-media.md, scripts/txt/import_txt.py, scripts/txt/login_handoff.py, scripts/txt/submission.py, scripts/txt/web_media.py, tests, version.json)

### 变更

- TXT 脚本同批首次确认账号，后续静默复核 UID；中转上传与最终写入分阶段授权，新建目标并入最终导入。
- 更新交付、TXT 工作流与官网媒体/登录交接边界；保留同批授权与未确认不写入。
- 新增创建者交接与登录交接回归测试。

## v4.0.37 — 2026-12-25

影响面：memo-cardest(SKILL.md, README.md, agents/openai.yaml, references/card-delivery.md, references/batch-next.md, references/review-v2.md, references/txt/*, scripts/mc4.py, scripts/readback_gate.py, scripts/review_ledger.py, scripts/scan_progress.py, scripts/visual_progress.py, scripts/txt/*, tests, version.json)

### 变更

- G4 审核改为每批最多 10 张即 verify 归档；修稿后按变化/缺证据队列复审，不积压整批待验。
- TXT 新建脚本与 APKG 上传先读取官网昵称和 UID，每次提交确认当前账号；账号未确认不写入。
- 交付/批次入口、回读门禁与审核账本同步；预览、扫描进度和 TXT 导入/登录交接边界更新。
- 保持未验、证据不足、账号不符不冒充通过；不改变既有制卡与写入契约。
## v4.0.32 — 2026-12-23

影响面：memo-cardest(SKILL.md, README.md, agents/openai.yaml, companion.json, references/, docs/, scripts/mc4.py, scripts/api_batch.py, scripts/txt_batch.py, scripts/check_updates.py, scripts/deliver.py, scripts/markji-preview/markji-preview.cjs, tests, version.json)

### 变更

- TXT、新建/修改正文的 OpenAPI、官网 Excel、APKG 中转统一由 `mc4.py next` 按同批路线、台账与回执续跑；未知提交/错批/过期证据先核对，禁止重复提交。
- 正式开工使用 `next --startup` 衔接 S0；日常只读检查与启动同步分开，原 API/TXT 命令继续兼容。
- 把 Memo-TXT 的容器、校验、导入和图片回填并入 MC4；独立 memo-txt 改为旧调用兼容入口，并从系列安装清单移除。
- 主入口按需拆分材料、设计、验收、特殊任务与批次记录参考（docs/、references/task-routing.md 等）；`mc4.py check-sync` 核对三端版本、文件与旧命令转发。
- 交付与视觉门禁接入统一批次入口，未验/证据不足不冒充通过；预览渲染器同步边界。

## v4.0.31-beta — 2026-12-23

影响面：memo-cardest(SKILL.md, README.md, agents/openai.yaml, references/, scripts/mc4.py, scripts/api_batch.py, scripts/txt_batch.py, scripts/txt/web_batch.py, scripts/check_sync.py, scripts/test_mc4.py)

### 变更

- TXT、新建及修改正文的 OpenAPI、官网 Excel 和 APKG 中转统一从 `mc4.py next` 续跑。按同批路线、台账与回执指明下一步，遇到提交不明、错批或过期证据先核对，禁止重复提交。
- 正式开工使用 `next --startup` 衔接 S0。日常只读检查与启动同步分开，原 API、TXT 检查命令继续兼容。
- 主入口前置 S0–G4 及停止条件；材料、设计、验收、特殊任务与批次记录分成按需参考。
- `mc4.py check-sync` 核对三端系列清单、版本、文件差异、独立 TXT 入口和七条旧命令的转发。

## v4.0.30-beta — 2026-12-23

影响面：memo-cardest(scripts/check_updates.py, scripts/test_check_updates.py, SKILL.md, README.md, references/capability-map.md, references/web-deck-management.md, scripts/web_deck.py, docs/images/, scripts/txt/)

### 变更

- 系列同步和新技能发现均跳过已并入 MC4 的 Memo-TXT，旧清单也不会重新推荐安装。
- 将官网建空牌组、改名预检与独立回读并入主入口，保留原有两张示例图。
- 停用独立 TXT 技能。只交文件记为 txt-file，批次检查、交付与官网文本导入统一复核同稿的逐卡视觉证据和网页粘贴稿。

## v4.0.29-beta — 2026-12-23

影响面：memo-cardest(SKILL.md, README.md, agents/openai.yaml, companion.json, references/txt/, references/txt-workflow.md, references/txt-visual-gate.md, references/creator-preview.md, references/behavioral-evals.md, scripts/txt/, scripts/txt_batch.py, scripts/deliver.py, scripts/markji-preview/markji-preview.cjs)

### 变更

- 把 Memo-TXT 的容器、校验、导入与图片回填实现并入 MC4，TXT 制卡沿用 MC4 单一 S0–G4 主流程。
- 新增 TXT 批次断点检查；`validate` 和旧 `finalize` 只报告结构结果，只有绑定逐卡 G4 回执的 `deliver` 才生成交付教程。
- `memo-txt` 改为旧调用兼容入口并转回 MC4；从 Memo 系列安装清单移除该独立支线。
- 拒绝缺少当前 MC4 视觉回执或失去逐卡证据的 TXT 交接。
- 旧入口缺少内置模块时不再给出与本地 Beta 版本不符的固定版本号。

## v4.0.27 — 2026-12-21

影响面：memo-cardest(SKILL.md, README.md, agents/openai.yaml, references/review-v2.md, references/creator-preview.md, references/txt-visual-gate.md, scripts/capture_reuse.py, scripts/review_ledger.py, scripts/deliver.py, scripts/task_delivery.py, scripts/api_batch*.py, scripts/check_*.py, scripts/markji-preview/markji-preview.cjs, tests, version.json)

### 变更

- G4 修稿复用：修稿前归档已看卡，修后 capture 自动只重截变化或缺图卡，只实看 queue 中变化/缺有效观察的卡；整稿哈希变化本身不要求全量重截。
- 新增 capture_reuse.py 与审核账本/回归测试，复用旧观察必须有有效哈希与证据。
- 成品交接防漏交：preview_ready 只表示平台启动，用户可见回复必须含 final_message 的可点击链接；缺少就补发，不以直传脚本绕过。
- API 任务范围改为单批平台就绪，最终走任务级交付；写后最终回复附回读核对后的链接。
- API/TXT 视觉门禁、交付与预览渲染器同步上述边界，不改变未验项不得冒充通过的规则。
## v4.0.24 — 2026-12-18

影响面：memo-cardest(SKILL.md, README.md, agents/openai.yaml, references/pure-copy.md, references/change-journal.md, references/content-acceptance.md, references/merge-decks.md, scripts/copy_batch.py, scripts/change_journal.py, scripts/upload_task.py, scripts/upload_example.py, scripts/test_copy_batch.py, tests, version.json)

### 新增

- 同牌组原样复制到新章：`copy_batch.py` 冻结源快照，支持纯复制路线；写前复核、试写和全量独立回读，不按新稿重截图。
- 纯复制使用源卡快照、写前复核与全量回读代替正文视觉和平台交接；改内容、换媒体或无完整快照仍走普通 G4。
- 混合批次需拆开或整批走 G4；合并牌组流程补充与纯复制的边界。

### 变更

- `change_journal`、`UploadTask` 和 API 批量入口接入纯复制计划/provenance；上传示例同步。
- 新增纯复制回归测试与说明；不改变普通制卡、改卡、删除与合并契约。
## v4.0.23 — 2026-12-16

影响面：memo-cardest(SKILL.md, README.md, agents/openai.yaml, references/review-v2.md, references/review-policy.json, API/TXT 视觉门禁, deliver.py, task_delivery.py, tests, version.json)

### 变更

- 统一 G4 审核与归档口径（review-v2）：上传前全量视觉核验；上传后必须全量独立回读并程序比对，一致卡不再重复截图/看图，仅差异或证据不足的卡补证复审。
- API 试卡复用写前视觉证据，写后独立回读逐卡比对；试卡门禁与批量入口同步。
- 交付工具补充任务级范围、批次绑定与审核策略；未验项不冒充通过。

## v4.0.22 — 2026-12-09

影响面：memo-cardest（交付批次路径、视觉门禁、Creator 预览、审材料/行为评测、回归测试）

### 修复

- 交付批次路径比较统一 resolve，修复 Windows 临时目录导致同一批次被误判的问题。
- TXT/API 逐卡视觉验收与 Creator 预览边界同步收紧，未验项不冒充通过。
- 审材料与行为评测补充稳定版候选回归说明；不改变已发布业务契约。

## v4.0.20 — 2026-12-07

影响面：memo-cardest（审材料与内容验收、API 批量门禁、TXT/API 逐卡视觉验收、检查平台交接、预览渲染器、交付与重排、系列同步与更新检查、回归测试）

### 新增

- 审材料、内容验收与答案来源核对拆成独立门禁，正式写入前按证据推进；内容不全或来源冲突时暂缓。
- API 批量入口统一 `api_batch.py next`，配套 `api_batch_gate.py` 的 freeze、stage、media-review、approve-local、approve-client、approve-preview。
- 新增内容验收 `content_gate.py` 与卡片重排参考；卡片正文、图片引用、答案线和交付范围分层核对。
- 原生图片语法与 `check_pic_refs.py`；缺 `[Pic#ID/<fileId>#]` 前缀在 journal init/begin 即阻断。
- 写互斥与止损 `write_guard.py`：按牌组机器级锁，支持 request-stop/status/clear-stop。
- 半写批次取证 `check_api_visual.py capture/verify --verified-subset`；只对已 verified 且有独立 GET 快照的卡取证，不签全批回执。
- 视觉/活动进度与交付工具：`visual_progress.py`、`activity_progress.py`、`run_with_activity.py`、`deliver.py`，供 Memo Studio 显示检查和调试状态，不改变门禁结论。
- 预览渲染器降低并发、增强超时/缓存与官网 Web 卡面支持，供检查平台与本地预览交接。

### 变更

- 统一系列同步入口 `references/series-sync.md`，更新检查 `scripts/check_updates.py` 与测试；维护收尾走 `maimemo-publisher` 本地 Beta 与三端同步。
- `UploadTask`、journal 与媒体回读流程按新批次证据和 `source_material` 语义收敛；写前要求单实例锁、启动首行和心跳。

### 修复

- Windows `os.replace` 瞬时占用重试，避免 journal/进度写入中途退出。
- 身份摘要覆盖 `source_material`，避免带该字段的任务被误判为 `root_identity_changed`。

## v4.0.11-beta.1 — 2026-12-01

影响面：memo-cardest（SKILL.md、README、API 批量入口与门禁、TXT/API 视觉验收、检查平台交接、预览渲染器、UploadTask、活动状态与回归测试）

### 新增

- 审材料流程合并：取材、原件、页序、预检、OCR 授权与图形/表格盘点统一入口，减少重复交接。
- 检查平台交接：API 正式批量写入前、TXT 实际导入前启动本地检查平台；截图/报告/Memo Studio 进度不替代这一步。
- API 批量统一入口 `scripts/api_batch.py next`，配套 `api_batch_gate.py` 的 freeze/stage/media-review/approve-local/approve-client/approve-preview。
- 原生图片语法 `scripts/check_pic_refs.py`：卡正文必须写 `[Pic#ID/<fileId>#]`，缺前缀在 journal init/begin 即阻断。
- 写互斥与止损 `scripts/write_guard.py`：按牌组机器级锁，支持 request-stop/status/clear-stop。
- 半写批次取证：`check_api_visual.py capture/verify --verified-subset`，只对已 verified 且有独立 GET 快照的卡取证。
- 视觉进度与活动状态：`visual_progress.py`、`activity_progress.py`、`run_with_activity.py`，供 Memo Studio 显示“AI视觉检查/调试中”，不改变门禁结论。
- 检查平台图片取证：记录解码后绘制状态、位置、裁切/遮挡和异常尺寸。

### 变更

- 预览渲染器降低并发、增强超时/缓存和离线资源处理，支持官网 Web 卡面与检查平台链接。
- creator-preview、api-pilot、api-visual、txt-visual 文档同步新入口与交接边界。
- `activity_progress.py` 重复更新保留开始时间；`review_activity.py` 支持无进度条的逐卡视觉验收状态。

### 修复

- `UploadTask` 身份摘要覆盖 `source_material`，避免带该字段的任务被误判为 `root_identity_changed`。
- `change_journal.save()` 对 Windows `os.replace` 瞬时占用重试；媒体/盘点进度同样重试。
- 常规长任务要求单实例锁、启动首行和心跳；新增行为评测。

## v4.0.0-beta — 2026-11-30

影响面：memo-cardest（SKILL.md、README、审材料与交付门禁参考、API 批量入口与门禁脚本、检查平台交接与截图取证、答案来源核对、原生图片语法、逐卡验收脚本与回归测试）

### 新增

- **审材料**：合并原 G1.3／G1.4／G1.4.1／G1.5。先取材并认原件（公众号先取正文；Word 先留原件；老 `.doc` 保留原件并另建可审计 DOCX 工作副本），适用多页先逐页核序，再用核准输入做预检与提取，确需正文 OCR 才在授权后走 `memo-mineruocr`；可读后图形与表格共用一次盘点，同时命中只交接一次 `memo-canvas`，图片三档与表格样式分别确认。
- **检查平台交接**：API 正式批量写入前、TXT 实际导入前，用全批定稿启动本地检查平台并交可点击链接；截图、报告和 Memo Studio 进度不替代这一步。
- **API 批量统一入口** `scripts/api_batch.py next`：只读路由，按 journal、冻结、试卡和回执证据给出当前步；配套 `scripts/api_batch_gate.py`（freeze、stage、media-review、approve-local、approve-client、approve-preview）与试卡门禁，先试卡后扩量。
- **答案来源核对**：试卷／题库类卡片在定稿或写入前对照原卷与答案表；答案冲突或破损未核清时暂缓相应题。
- **原生图片语法**：新增 `scripts/check_pic_refs.py`，卡正文必须写 `[Pic#ID/<fileId>#]`；`change_journal` 的 `init` 与 `begin` 会阻断缺前缀标签。
- **写入互斥与止损**：新增 `scripts/write_guard.py`，按牌组持有机器级锁，提供 `request-stop`／`status`／`clear-stop`；`UploadTask` 按牌组持锁，一个执行器只写一个牌组。
- **半写批次取证**：`check_api_visual.py` 的 `capture`／`verify` 支持 `--verified-subset`，只对已 verified 且有独立 GET 快照的卡取证，返回 `subset_reviewed`，不签全批回执。
- **G4 视觉进度**：新增 `scripts/visual_progress.py`，在 DSH 显示「AI视觉检查」进度；只影响展示，不改门禁结论。
- **活动状态**：新增 `scripts/activity_progress.py` 与 `scripts/run_with_activity.py`，为没有可靠总数的调试／准备工作写短时效活动记录，并可在长命令运行时发布标签与详情；供 Memo Studio 显示。
- **检查平台图片取证**：截图记录图片的解码后绘制状态、位置、裁切／遮挡和异常尺寸标记，供逐卡核对。

### 变更（契约）

- 自定义写脚本必须在 `UploadTask.execute_write`／`retry_rejected` 内发请求；只调用 `begin`／`open` 不算通过。
- 批次存在 `binding.json` 时，`verify` 必须使用默认 G4 快照路径，`finish` 需要 `visual_delivery=pass` 才算完成。
- 写入许可按牌组隔离：跨牌组复用同一执行器会被拒绝，每个牌组各起执行器。
- 审材料编号取代 G1.3—G1.5；文档和提示词中的旧编号引用需同步改写。

### 迁移

- 旧计划中缺 `ID/` 的 `[Pic#…]` 会被 `change_journal init` / `begin` 拒绝：先按 `check_pic_refs.py` 修正，或重建 journal；故意展示源码时显式转义开括号。
- 仅 `begin` 后裸发 HTTP 的脚本会被 `check_api_write_script.py` 拒绝，需改为 `execute_write`。
- 跨牌组复用同一写执行器会报 `one_deck_per_write_executor`，按牌组各起执行器。
- 有绑定的批次改用默认 G4 快照路径；旧报告缺采集时绑定的重新 `capture`，不手工补造。
- 老 `.doc` 和 Word 图片媒体：预检标记 `legacy_word`，要求逐题原件／转换件版面对照；高风险 `picture` 另需原 Word 上下文与实际字节的视觉比对。
- 历史无绑定批次、多 journal 修复链、纯移卡和 TXT 仍按各自原流程。

### 修复

- `single_instance` 获取锁失败时不再进入解锁分支，避免未持锁误放锁。
- `audit_docx_media` 读取嵌套 `drawing`／`pict` 的尺寸；`docx_coverage` 识别表格内段落，避免误当正文。
- `upload_task.verify` 先取独立 GET 快照并落盘，再变更 journal，避免快照与记录错位。

### 测试

- 新增 `test_api_batch`、`test_api_batch_gate`、`test_check_visual_media`、`test_visual_progress`、`test_write_guard`；扩充 `test_change_journal`、`test_check_api_visual`、`test_docx_coverage`、`test_api_write_script` 等回归。

## v3.0.0 — 2026-11-29

影响面：memo-cardest（SKILL.md、README.md、逐卡验收参考、截图 CLI、API 回读与门禁脚本及测试）

- 普通 TXT：基于最终文件逐卡看图；改稿后旧截图不能用于交付。
- OpenAPI 创建／改卡：用独立 GET 回读的正文取证，区分写入一致与视觉验收；修复后覆盖原批次全部卡。发现自身错误保留修复前后的证据与反馈 Markdown。
- 技能自带截图 CLI，可单卡、全量或仅截异常；不分发官网资源。Windows 上使用经验证的官网 Web 卡面，未支持的内容或线上媒体不算通过。此版本的本地视觉门禁不等于已在手机或已登录官网验收。

## v2.8.2 — 2026-11-29

影响面：memo-cardest(change_journal.py, CHANGELOG.md, version.json)

### 修复

- change_journal.save() 对 Windows 上 os.replace 的瞬时 PermissionError 重试，避免批量写卡中途退出。

## v2.8.1 — 2026-11-29

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, version.json, agents/openai.yaml, references/long-running-scripts.md, references/behavioral-evals.md, scripts/single_instance.py)

### 新增

- 长任务脚本约定：OS 单实例锁、启动首行、心跳、重跑前查进程；--limit 不是并行许可。
- single_instance.py 跨平台文件锁；新增行为评测 AE。

## v2.8.0 — 2026-11-29

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, version.json, agents/openai.yaml, references/upload-progress.md, scripts/upload_task.py, scripts/repair_upload_identity.py)

### 修复

- identity digest 覆盖 source_material，避免 Python/JS 定义不一致导致全部任务显示“实时进度不可用”。
- 新增 UploadTask.refresh_identity()，媒体 fid 替换后、snapshot 前刷新。
- 新增 repair_upload_identity.py：仅对 completed/aborted 任务做 dry-run/备份修复。

## v2.7.1 — 2026-11-28

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, version.json, agents/openai.yaml, references/official-update-logs.md, references/verified-syntax.md, scripts/fetch_markji_update_logs.py)

### 新增

- 直接读取官方更新日志：公开接口 /api/v1/system/update_logs，无需登录；抓取脚本 fetch_markji_update_logs.py。
- 官方 2026.11 明确“支持挖空内文本添加样式（App 5.25+）”，与实卡验证一致。
- 权威顺序补充官方更新日志，高于 tutuji 社区 FAQ。

## v2.7.0 — 2026-11-28

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, version.json, agents/openai.yaml, references/verified-syntax.md, references/quality-and-troubleshooting.md, references/behavioral-evals.md)

### 变更

- 新增已验证语法登记：真实客户端行为优先于 tutuji 社区 FAQ。
- 普通挖空内嵌 [T#B#...] 样式已验证支持（2026-11-28，7-4/10-1 实卡）；旧规则“必须去掉内层样式”作废。
- 公式 [E##...] 仍不能嵌进 F#；文档冲突时先做最小样卡，不直接删功能。

## v2.6.2 — 2026-11-29

影响面：memo-cardest(SKILL.md, references/behavioral-evals.md, references/formula-cards.md, references/media-safety.md, references/merge-decks.md, references/upload-progress.md, references/wechat-source.md, CHANGELOG.md, 版本元数据)

- 缩短技能入口约 14%，牌组合并、Word 媒体审计、公众号、公式和 API 上传细节按需读取。
- 保留现有提问、等待确认和写入授权规则，补充单张 TXT、批量 TXT 和含图 API 的流程回归场景。

## v2.6.1 — 2026-11-26

影响面：memo-cardest(media_progress.py, scan_progress.py, CHANGELOG.md, version.json)

### 修复

- Windows 上 os.replace 遇到瞬时占用时重试，避免媒体/盘点进度写入中途 PermissionError。

## v2.6.0 — 2026-11-26

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, version.json, agents/openai.yaml, references/upload-progress.md, scripts/scan_progress.py, scripts/test_scan_progress.py)

### 新增

- 只读盘点进度：scan_progress.py 写 v1/scan，任务级显示章/卡进度，不把每个 GET 当进度。
- 与 media、card upload 分开；不进入 API 上传任务列表。

## v2.5.0 — 2026-11-26

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, version.json, agents/openai.yaml, references/upload-progress.md, scripts/media_progress.py, scripts/test_media_progress.py)

### 新增

- 媒体阶段独立进度：media_progress.py 写入 v1/media，不混入卡片 verified 计数。
- 每张/每 5 秒更新；30 秒无心跳过期；完成或进入卡片 journal 时关闭。

## v2.4.0 — 2026-11-26

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, version.json, agents/openai.yaml, references/upload-progress.md, references/behavioral-evals.md, scripts/check_api_write_script.py, scripts/test_api_write_script.py)

### 新增

- API 写脚本前置检查：裸 `urllib`/`requests` 写请求、或 `UploadTask` 未接入 `begin/open` 时退出码 1，必须先重写再运行。
- 只读 GET 脚本不误报；已接入 `UploadTask` 的脚本通过。
- `upload-progress.md` 与 G4 增加硬门禁；新增 AC 行为评测场景。

## v2.3.0 — 2026-11-26

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, version.json, agents/openai.yaml, references/designer-style.md, references/design-toolbox.md, references/behavioral-evals.md)

### 变更

- 默认卡片样式来源改为 `memo-designer`；已支持的 word / choice / term 按对应 `card/*.md` 和冻结模板执行。
- `style` 留痕改为 `sample | deck-first | designer | custom`；旧 `toolbox` 仅兼容，不再作为默认。
- `design-toolbox.md` 降级为历史参考；没有对应题型模板时先要样卡，不凭空造版式。
- 新增 AB 行为评测场景。

## v2.2.0 — 2026-11-26

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, version.json, agents/openai.yaml, references/wechat-source.md, scripts/fetch_wechat_article.py, scripts/test_wechat_article.py)

### 新增

- 微信公众号文章材料入口：支持文章 URL 或保存的 HTML，提取 `#js_content` 正文、`data-src` 图片、子文章链接。
- 图片按 URL/hash 去重，默认 `needs_review`，不自动生成 `[Pic#]`；索引文章先确认抓取范围，不默认全抓。
- 抓取失败要求用户保存 HTML，不伪造正文；保留来源 URL、标题、公众号和抓取时间。
- 公众号来源仍经过 G1 章节确认、表格/图片审查和写入授权。

## v2.1.0 — 2026-11-26

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, version.json, agents/openai.yaml, references/chapter-confirmation.md, references/behavioral-evals.md, scripts/check_chapter_plan.py, scripts/test_chapter_plan.py)

### 新增

- 章节切分硬门禁：只有明确切法才算已回答；`按章节/按教材/分一下` 仍必须提问。
- 新任务换材料、牌组或切分粒度时必须重新确认；上次答案不能复用。
- 生成/写入前保存 `chapter_plan.json` 并运行 `check_chapter_plan.py`；未通过不生成、不写入、不批量上传。
- `ask_user_question` 不可用时用编号问题文字停止；goal/自动续跑不得绕过。
- 新增 AA 行为评测场景。

## v2.0.0 — 2026-11-26

影响面：Word 来源卡片的图片核对、写入计划和回读核验。

- 从原题逐项核对图片、选项顺序及对应说明，漏图或错配时阻止写入。
- 迁移：创建卡片或更新正文的计划项必须声明 source_material。Word 来源提供 docx_manifest 的绝对路径；其他来源填 non_docx。纯移动不受影响。
- 离线验收：浙江化学原卷案例，全套 156 项测试通过。

## v1.23.0 — 2026-11-26

影响面：Memo-Cardest 的材料预检、正文提取和 MinerU 交接入口。

- 在 G1.4 前增加页序检查：对多页 PDF 和连续扫描图逐页读印刷页码，复核异常，确认错序后生成新副本。G1.4、正文提取和 OCR 交接入口拒绝缺少或不匹配的页序结果。

## v1.22.2 — 2026-11-25

影响面：制卡交付前的语法检查。

- 补充方括号转义、挖空分隔符、挖空嵌套和选择题换行四组正反例。

## v1.22.1 — 2026-11-25

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, version.json, agents/openai.yaml)

### 修复

- G1.4.2 明确触发条件：仅 `.docx` 且含媒体引用时执行；TXT、Markdown、PDF、网页、API 卡片直接跳过。

## v1.22.0 — 2026-11-25

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, version.json, agents/openai.yaml, references/media-safety.md, scripts/audit_docx_media.py, scripts/check_media_refs.py, scripts/test_media_safety.py)

### 新增

- DOCX 媒体审计：按 relationship/media part 读文件头，WMF/EMF、类型不一致、外部链接和缺失 part 全部 `needs_review`，不自动生成 `[Pic#]`。
- 保留原件、段落锚点和 Word 显示尺寸/像素尺寸比例；尺寸异常只作待审信号，不直接拒绝。
- 逐引用媒体校验：每个 Pic 追溯到 accepted 记录、原件 hash 和转换后 hash；同一图可复用，不靠总数判断。
- 文档与技能规则明确：标点确认后还原文本，示意图走转换/重绘，未判明且影响题意的卡暂缓。

## v1.21.0 — 2026-11-24

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, agents/openai.yaml, version.json, references/txt-workflow.md, references/capability-map.md, references/tables.md, references/behavioral-evals.md, references/formula-cards.md, scripts/check_formulas.py, scripts/test_check_formulas.py)

- TXT 路线接入 Memo-TXT 的官网 APKG 中转，可复用图片和音频引用，不用 OpenAPI。仅交付 TXT 仍为离线操作；网页默认只预览最终导入，提交须经用户授权。
- 一并发布原 v1.20.1 待发修复：检查公式挖空标签嵌套和答案泄漏，并补充语法约束与回归测试。

## v1.20.1 — 2026-11-22

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, version.json, agents/openai.yaml, references/formula-cards.md, scripts/check_formulas.py, scripts/test_check_formulas.py)

### 修复

- 新增挖空泄漏检查：`nested_formula_in_cloze`、`cloze_leak_outside`。
- 明确 `[F#]` 内不能嵌 `[E##]`；答案内容不能漏在 F# 外；`[`/`]` 与 `% & # _` 必须正确转义。
- 检查器与测试覆盖 v1.2 残留断点、F# 内公式嵌套和挖空外漏。

## v1.20.0 — 2026-11-22

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, version.json, agents/openai.yaml, references/formula-colors.md, scripts/check_formulas.py, scripts/test_check_formulas.py)

### 新增

- 公式内部自定义颜色：`\textcolor{#RRGGBB}{...}`，支持六位十六进制和 KaTeX 命名色。
- 语义色范围与 `memo-designer` 对齐：关键 `#36B59D`、术语/易错 `#D16056`、模糊 `#EB9E27`、警告 `#DC663E`、中性 `#8E8E8E`。
- 检查器检查 `\textcolor` 的十六进制格式；颜色渲染仍需按 iOS / Android / 网页客户端抽查。

## v1.19.0 — 2026-11-22

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, version.json, agents/openai.yaml, references/formula-cards.md, scripts/wrap_formula_lines.py, scripts/test_wrap_formula_lines.py, scripts/test_check_formulas.py)

### 新增

- `wrap_formula_lines.py` 默认改为 v1.3 结构：`[E##[F#n#块] \allowbreak [F#n#块] ...]`。
- `\allowbreak` 放在同组 F# 标签**之间**的公式顶层；避免放进单个 F# 内部导致不折行。
- 新增 `--mode formula` 作为不挖空的纯公式整行包裹。
- 检查器区分 v1.2 的“F# 内部 allowbreak”与 v1.3 的合法顶层断点。

## v1.18.1 — 2026-11-22

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, version.json, agents/openai.yaml, references/formula-cards.md, scripts/wrap_formula_lines.py, scripts/test_wrap_formula_lines.py)

### 修复

- 修正整行包裹默认：`--mode formula` 输出 `[E##...]`，可使用 `\allowbreak` 换行。
- `--mode cloze` 输出 `[E##[F#n#...]]`，不再声明自动换行；嵌套挖空不能依赖 `\allowbreak`。
- 测试覆盖 formula/cloze 两种模式。

## v1.18.0 — 2026-11-22

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, version.json, agents/openai.yaml, references/formula-cards.md, scripts/wrap_formula_lines.py, scripts/test_wrap_formula_lines.py)

### 新增

- 整行包裹 + 换行生成器：`scripts/wrap_formula_lines.py`。
- 初始版本默认 cloze；v1.18.1 改为默认 formula，cloze 只用于短行。
- 生成到 `content_wrapped`，不覆盖原正文；图片/选择题/卡片引用标签明确报错，不静默吞掉。

## v1.17.1 — 2026-11-22

影响面：memo-cardest(SKILL.md, references/formula-cards.md, version.json, CHANGELOG.md, README.md, agents/openai.yaml)

### 规则

- 纯公式行整行只放一个 `[E##...]`，不再拆成多个公式片段；
- 行内公式保留在句子中，不把整句中文塞进公式；
- 公式 + 中文说明时，中文放在公式外。

## v1.17.0 — 2026-11-22

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, version.json, agents/openai.yaml, references/formula-cards.md, scripts/check_formulas.py, scripts/test_check_formulas.py)

### 新增

- 公式卡交付前检查：`scripts/check_formulas.py cards.json`，报告 `$` 残留、未闭合公式、空公式、悬挂运算符、花括号不平衡和已知 OCR 可疑形态。
- 公式先占位再解析；标题、items、要点、易错、答案、备注统一走同一修复流程。
- 明确公式卡不能用脚本通过代替客户端渲染验收；可疑公式没有原图证据时标“待核对”，不猜补。

## v1.16.3 — 2026-11-14

影响面：memo-cardest(CHANGELOG.md, references/behavioral-evals.md)

### 测试

- 行为评测新增场景 Y：表格依赖缺失后复制 CSS、自写 HTML、用 Python Playwright 截图，或删标题/改宽改字号后先出图再问用户，均判失败。
- 对应 memo-canvas v2.1.2 的表格默认参数硬约束与 `doctor --require table`。

## v1.16.2 — 2026-11-13

影响面：memo-cardest(SKILL.md, CHANGELOG.md, references/merge-decks.md)

### 改进

- 牌组合并的目标问题新增「并入其中一个源牌组（由你替我选）」选项，适应用户不在意并到哪一个的情况。
- 选该选项时按“牌组名更宽 → 章节/卡片更完整 → 第一个源牌组”判断，并明确输出 `target_choice` 与理由，不静默选择。

## v1.16.1 — 2026-11-13

影响面：memo-cardest(CHANGELOG.md, README.md, references/merge-decks.md, scripts/merge_apply.py)

### 修复

- 增加 `--skip-existing`：先复制样本再跑全量时，跳过目标牌组中已存在的相同正文，避免样本卡被重复创建。
- 复制报告分别列出跳过重复和跳过已存在。

## v1.16.0 — 2026-11-13

影响面：memo-cardest(README.md, CHANGELOG.md, references/merge-decks.md, scripts/merge_apply.py, scripts/test_merge_apply.py)

### 新增

- API 直连复制：`scripts/merge_apply.py` 从 plan 创建目标章节和卡片，默认 dry-run；写操作必须显式 `--apply --allow-upload`。
- 支持 `--sample` 单张样本验收、`--skip-duplicates` 去重策略；不删除、不移卡、不改名。
- 计划含内部链接时拒绝执行，避免在链接重写尚未接入时把断链当成功。
- 增加 4 项离线测试；真实复制不替代客户端媒体验收。
- 牌组合并仍不执行删除；源牌组由用户验收后手动删除。

## v1.15.0 — 2026-11-13

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, references/merge-decks.md, references/behavioral-evals.md, scripts/merge_plan.py, scripts/test_merge_plan.py)

### 新增

- 增加牌组合并只读计划：`scripts/merge_plan.py` 读取源/目标牌组、章节和卡片，分类内部链接、外部出链、外部入链，统计重复卡、同名章节、空章节、图片/音频样本，生成 `merge-plan.json` 与 `merge-preview.md`。
- 增加 `references/merge-decks.md`：目标牌组由用户创建、API 不能建牌组、纯 TXT 不能修链接、C 路线、检查点与“不删除源牌组”的硬边界。
- 增加行为评测场景 X：合并时先删源、自动建牌组、自动去重或未验收提示删源均判失败。
- 当前阶段只读；复制、C 路线匹配和链接重写尚未接入执行脚本，不宣称已自动合并。

## v1.14.8 — 2026-11-12

影响面：memo-cardest(SKILL.md, CHANGELOG.md, references/upload-progress.md, references/api-workflow.md, references/behavioral-evals.md)

### 修复

- 明确 API 写操作（创建/修改/移动卡片）绕过 `UploadTask` 时，Memo Studio 不会显示任务；这是脚本未登记，不是插件故障。
- 要求写前接入 `UploadTask`；接不上就停下并告知“本次进度不可见”，不能先写再解释。
- 只读 GET 不要求登记；章节/牌组/媒体操作也不在卡片上传进度协议内。
- 行为评测新增场景 W：临时脚本绕过 UploadTask 写卡判失败。

## v1.14.7 — 2026-11-12

影响面：memo-cardest(CHANGELOG.md, references/api-workflow.md, references/batch-delete.md)

### 文档

- 明确移卡接口的官方 `api_bundle.yaml` 仍把 `deck`/`chapter` 标为 required，但实际运行时把 OpenAPI 长 ID 放进 body 会 400 `not a valid ObjectId`；这是 schema 与运行时行为的偏差，不是用户漏传。
- 移卡以 URL 携带牌组/来源章节、body 只放 `card_ids`/`to_chapter_id` 为可执行契约；不照抄 schema required 列表。

## v1.14.6 — 2026-11-12

影响面：memo-cardest(CHANGELOG.md, references/api-workflow.md, references/batch-delete.md, references/behavioral-evals.md)

### 修复

- 明确移卡接口 body 只允许 `card_ids` 和 `to_chapter_id`；把 `deck`/`chapter`/`deck_id`/`chapter_id` 长 ID 塞进 body 会返回 400 `not a valid ObjectId`，与创建接口同类。
- 批量删除文档补充移卡 URL 已带来源章节、不要重复放长 ID 的说明。
- 行为评测新增场景 V：移卡 body 塞 deck/chapter 长 ID 判失败。

## v1.14.5 — 2026-11-12

影响面：memo-cardest(README.md, CHANGELOG.md)

### 文档

- Memo Studio 的 npm 包已发布为 `memo-studio-dsh@0.1.9`；更新桌面端入口的安装说明和旧本地 link 名兼容说明。

## v1.14.4 — 2026-11-12

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, references/credentials.md, references/behavioral-evals.md)

### 修复

- 明确“用我的 API 查看/读取/核对/看样卡”只授权只读 GET，不等于 API 交付路线；读取完成后仍要单独问 API 写入还是 TXT。
- 凭证存在、读取成功、看到目标牌组都不能替代 G0 路线确认，也不能授权创建/修改/删除。
- 行为评测新增场景 U：把“用 API 查看”当成 API 交付、跳过路线询问判失败。

## v1.14.3 — 2026-11-09

影响面：memo-cardest(SKILL.md, CHANGELOG.md)

### 变更

- G2 语法边界更新：行内公式 `[E##...]` 由“未验证扩展”改为**已验证可用**——2026-11-09 在真实牌组批量写入并渲染通过；可写在句子中间，只有行首的 `E` 才算独立公式。
- 公式选项、公式挖空、删除线仍不当全局默认，照旧要求最小样卡实测。

## v1.14.2 — 2026-11-07

影响面：memo-cardest(README.md, CHANGELOG.md, companion.json)

### 新增

- 新增 `companion.json`（schema 1）：列出 Memo 系列技能、上传进度协议根目录和 Memo Studio 下载地址，作为两边轻量兼容契约。
- README 明确：Memo Studio 当前只做技能指南和只读进度，暂不读取 Cardest 版本/状态做检测；契约不是主技能硬依赖。

## v1.14.1 — 2026-11-07

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, references/image-redraw.md)

### 变更

- G1.4.1 从“化学任务才问结构式”改为**每次制卡/改卡先问视觉内容**：表格、统计图/示意图、公式图、化学结构式或反应式。
- 用户回答“有/不确定”时检查材料并交给 `memo-canvas`；回答“没有”时记 `visual: user-none`，但仍执行 G1.5 表格扫描，不能因用户说没有就跳过明显表格/图形。
- 纯语法审查可跳过；用户已经说明过时不再问。

## v1.14.0 — 2026-11-06

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, references/api-workflow.md, references/behavioral-evals.md, references/change-journal.md, references/image-redraw.md, references/upload-progress.md, scripts/change_journal.py, scripts/upload_task.py, scripts/test_upload_task.py, scripts/test_registry_discovery.py, scripts/fixtures/*)

### 新增

- G1.4.1 化学任务先问「有没有化学结构式或反应式」：有/不确定交给 `memo-canvas`，没有记 `figures: chemistry-none`；不默认化学任务一定有结构，也不把结构只交给 OCR。
- 新增 `scripts/upload_task.py` 上传任务登记与心跳模块：原子登记、恢复、执行者锁、显式 `retry-rejected`、未知结果不重发；`change_journal.py` 增加共享 `mutate()` 与 `retry-rejected` 原子变更。
- 上传进度文档补齐注册目录、心跳、会话绑定、换清单、ETA 与安全重试边界。

### 测试

- 更新器 65、变更清单 31、source inspector 5、resolver 4、upload_task 15、注册发现 5，共 125 项离线测试通过。

## v1.13.5 — 2026-11-04

影响面：memo-cardest(技能名称、调用示例与系列引用) / memo-ankigo / memo-txt

- 将 Anki 迁移技能标识统一为 `memo-ankigo`，TXT 技能标识统一为 `memo-txt`，更新安装路径与系列引用。
- 本次仅调整命名与文档；Anki 历史迁移包格式保持兼容。

## v1.13.4 — 2026-11-04

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, references/credentials.md, references/behavioral-evals.md)

### 修复

- 明确 API 路线不再询问“专业版/非专业版”：API 可用即按 pro/4500；没有 key 只问/引导配置 key，不把会员状态当 API 前置。
- 凭证说明删除“没有凭证时问会员”的分支；会员问题严格限定在 TXT 路线、仅用于字数上限。
- 行为评测新增场景 S：已选 API 又弹专业版问题判失败。

## v1.13.3 — 2026-11-03

影响面：memo-cardest(README.md, CHANGELOG.md)

### 文档

- 将“为什么问题这么多”改为“为什么还要分步提问”，表达必要收敛，而不是问题数量本身。

## v1.13.2 — 2026-11-03

影响面：memo-cardest(README.md, CHANGELOG.md)

### 文档

- README 新增「为什么问题这么多」：说明分步提问是为了把模糊需求收敛成可执行约束，而不是要求用户一开始写完整提示词、让模型靠自觉补细节。
- 同步修正首次使用说明中的 TXT 会员问题与图表/图像重绘触发描述。

## v1.13.1 — 2026-11-03

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, references/visual-brief.md, references/behavioral-evals.md)

### 修正

- 明确图表同批的边界：G1.4.1 与 G1.5 只调用一次 `memo-canvas`，但图片三档和表格样式必须分开提问，不能合成一个模糊问题。
- 新增 `references/visual-brief.md`：figures/tables 结构化交接、逐项回报、单项失败不拖累全批。
- 行为评测 R 补充“分开提问 + 逐项回报”，禁止 all-or-nothing。

## v1.13.0 — 2026-11-03

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, references/image-redraw.md, references/table-decision.md, references/capability-map.md, references/tables.md, references/design-toolbox.md, references/satellite-framework.md, references/behavioral-evals.md)

### 变更

- MEMO-CARDEST: 图表统一路由到墨兰迪，新增图像重绘检查点。

### 新增

- G1.4.1 图像重绘审查：扫描公式、数学图、化学结构、流程图等交给 `memo-canvas`，由它选择原样/高清化/精美重绘。
- 表格与图形同时命中时只调用一次 `memo-canvas`，避免重复询问。

## v1.12.0 — 2026-11-03

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, references/txt-workflow.md, references/credentials.md, references/capability-map.md, references/behavioral-evals.md)

### 变更

- TXT 路线改为先确认会员状态：专业版单卡上限 5000、非专业版 2000；按更稳的 4500 / 1800 硬上限设计。
- API 路线由可用凭证视为专业版，使用 4500 上限，不重复询问会员。
- G3 增加单卡字数硬/软上限；G4 调用 MT 时交接 `--member pro|free`，由 MT 做同一口径的最终校验。
- 更新 TXT 交接、凭证、能力地图和行为评测，明确“TXT 不读凭证，但仍要确认字数上限”。

## v1.11.0 — 2026-11-02

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, references/source-preflight.md, references/behavioral-evals.md, scripts/inspect_source.py, scripts/test_inspect_source.py)

### 新增

- G1.4 强制源文件预检：识别 PDF/DOCX/图片的文字层，图片版/无文字层必须先问本地 OCR、MinerU 还是先不 OCR。
- 新增 `scripts/inspect_source.py`：只读检查文字层、图片数量与建议动作；不跑 OCR、不联网。
- OCR 统一交给 `memo-mineruocr`；说 Token 未配置前先用 resolver 核实；OCR 后仍回到 G1.5 检查表格。
- 行为评测新增场景 Q：图片版 docx 未先问 OCR。

## v1.10.1 — 2026-11-02

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md)

### 修复

- G1 样式来源改为显式选择：我发样卡 / 目标牌组首卡 / 工具箱默认 / 自己描述；不再在用户没选时静默 fallback 到工具箱。
- 样卡或首卡读不到源码时停下说明并请用户补样卡，不凭标题猜样式；留痕 `style: sample | deck-first | toolbox | custom`。

## v1.10.0 — 2026-11-02

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, references/capability-map.md)

### 新增

- README 首屏增加「能做什么（直接这样说）」表，把批量删除、表格、TXT、OCR、卡跳跳、Anki、答疑都放到用户第一眼能看到的位置。
- SKILL 增加能力提示与路由：用户问「你能做什么 / 有哪些功能 / 怎么用」时先回答能力地图，不直接进入 G0 路线提问。
- 首次使用完成同步选择后提示一次能力入口，明确「批量删除是内置能力，不用另装技能」；其他任务不反复播报。
- 新增 `references/capability-map.md`，记录触发说法、执行技能与边界。
- 同步更新 frontmatter description，让批量删除与支线路由更容易被技能发现。

## v1.9.3 — 2026-11-02

影响面：memo-cardest(README.md, CHANGELOG.md)

### 修正

- 「为什么是样卡」补上 T2 那一档：报告首页把 T2+T3 记为 usable（GPT-5.2 为 64.3%），只写 T3 的 26–35% 会让读者以为比原文更悲观。
- 去掉引用里的年份：报告页未写明发布年份，不替它断言。

## v1.9.2 — 2026-11-02

影响面：memo-cardest(README.md, CHANGELOG.md)

### 变更

- 定位改为样卡驱动：首屏一句话改成「你写一张样卡，它把整份材料按这个口径做完」，并说明它不复刻 Anki 社区那种手写卡（题面聚焦、只引导一个答案、合意困难）。
- 新增「为什么是样卡，不是自动生成」一节，引用 Memory Machines 的实测分布（可直接复习只占 26–35%），说明为什么把判断交回给写卡人，而不是让模型从零定题面。
- 撤掉「读完整本书自动出 500 张卡」那条劝退行；「30 秒判断」表改为围绕样卡、支链与 TXT 路线。
- 「长什么样」补一句：样卡定下来后，题型、挖空粒度、解释写法与章节切分都照它走。
- 常见问题补一条「不提供样卡能直接做吗」。

### 测试

- 仅 README 与 CHANGELOG 改动，未动执行器与 SKILL.md；结构自检通过（details/summary 配对、链接可解析、memo-series 块与生成结果一致）。

## v1.9.1 — 2026-11-02

影响面：memo-cardest(README.md, .gitattributes, CHANGELOG.md)

### 变更

- README 按「第一次来的人」重排：首屏给一句话定位、适用与不适用、效果示例和两条安装路线；执行顺序、能力清单、同步与网络边界等技术细节折叠进 details。
- 新增常见问题（会员、API key、删卡、重启、上传、自动更新、与 Anki 的关系）；安装说明改用四个客户端的技能目录，不再要求先读懂状态目录。
- 新增 .gitattributes，把 scripts 标为 vendored、references 标为 documentation，GitHub 侧栏不再把本技能统计成 Python 项目。

### 测试

- 仅文档与仓库元数据改动，未动执行器与 SKILL.md；README 结构自检通过（details/summary 配对、相对链接可解析、memo-series 块与生成结果一致）。
- 100 项离线测试未重跑（无代码变更）。

## v1.9.0 — 2026-11-02

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, references/auto-update.md, scripts/check_updates.py, scripts/test_check_updates.py)

### 变更

- S0 在 `sync_mode=auto` 下改为只读 `check --include-host --manual`：比较支链版本和主链本地/远端 HEAD，不再由 S0 直接 fetch/merge。
- 实际更新交给 `MemoCardestSync` / LaunchAgent；后台任务未安装时只报告有新版，提示安装或手动 `sync`。
- `once` / 用户手动执行仍使用 `sync`，保留一次性更新路径。
- 新增 `check --include-host`；主链检查通过 `git ls-remote` 只读比较 HEAD，不改技能文件。

### 测试

- updater 65 项、change journal 31 项、resolver 4 项，共 100 项离线测试通过。

## v1.8.0 — 2026-11-02

影响面：memo-cardest(SKILL.md, README.md, scripts/change_journal.py, scripts/test_change_journal.py, references/change-journal.md, references/api-workflow.md, references/quality-and-troubleshooting.md, references/behavioral-evals.md, version.json, agents/openai.yaml, CHANGELOG.md)

### 新增

- P0 本地卡片变更清单：稳定键、完整基线与预期、真实 ID 和逐项状态；排他锁与原子文件替换，拒绝覆盖既有任务。
- P0 写后回读比对：由调用方按实时文档提供独立 GET 的归一化快照，精确检查正文、语法版本与目标身份，输出差异摘要与逐项统计。
- 写前落盘 uncertain，区分写成功和回读一致；不内置 API 路径、不联网、不读凭证、不自动重试或恢复，不改变 TXT 和原客户端预览要求。
- 98 项离线测试通过（新增 31 项，原有 67 项）；两项独立模拟行为检查通过，技能结构校验通过。未测试真实账户、实时接口或客户端渲染。

## v1.7.3 — 2026-11-01

影响面：memo-cardest(SKILL.md, CHANGELOG.md, version.json, agents/openai.yaml)

### 优化

- 将 OCR、Anki 等支链的实现介绍收敛为任务路由，要求先读对应技能；保留上传授权、TXT 缺失即停、强制表格触发与写后回读边界。
- 明确表格判定、交付检查、支链清单、同步框架与行为评测引用的读取时机；不修改自动更新策略、运行时脚本或支链内容。

## v1.7.2 — 2026-11-01

影响面：memo-cardest(SKILL.md, references/batch-delete.md, CHANGELOG.md, version.json, agents/openai.yaml)

### 优化

- 将主入口重复的批量删除操作步骤集中到现有 `references/batch-delete.md`，明确处理前完整阅读；原有匹配、确认、建章、移动、回读及交接流程保持不变。
- 主入口保留禁止不可逆删除、预览确认、仅移动已确认范围及由用户手动删章的安全边界；不修改运行时脚本、授权或后台任务。
- 67 项离线测试、四份本地副本的结构与引用完整性检查通过；未执行真实账户操作或客户端渲染验收。

## v1.7.1 — 2026-11-01

影响面：memo-cardest(SKILL.md, CHANGELOG.md, version.json, agents/openai.yaml, references/api-workflow.md, references/auto-update.md, references/behavioral-evals.md, references/credentials.md, references/satellite-framework.md, references/table-decision.md, references/tables.md, references/txt-workflow.md)

### 优化

- 将凭证处理、TXT 交付及平台更新安装细节集中到现有 reference，主入口保留触发条件、安全边界和必读引用，减少重复说明。
- 统一启动同步、API 路线确认、密钥保存授权及表格技能缺失时的处理规则；不改变核心制卡质量关卡及批量删除边界。
- 不修改运行时脚本；67 项离线测试通过，两组各 20 个模拟决策场景均通过，未观察到核心需求回归（非真实 API 测试）。

## v1.7.0 — 2026-11-01

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, references/table-decision.md, references/behavioral-evals.md)

### 新增

- G1.5 开局表格审查：材料或待改卡片正文中出现真实表格时，强制调用 `memo-table`，不再让模型自行手写或跳过。
- 增加 `tables: found(N) → memo-table invoked` / `tables: none` / `tables: user-skip` 留痕，并补充场景 N 行为评测。

### 修复

- 修正常见漏触发：模型看到表格但按普通文本直接制卡。

## v1.6.0 — 2026-11-01

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, references/auto-update.md, scripts/windows/, scripts/macos/)

### 新增

- 自动更新安装器：Windows Task Scheduler 与 macOS LaunchAgent，每 6 小时同步所有已安装的 Memo 根目录。
- 自动更新不检测具体 Agent 进程，适配任意客户端；安装需要完全权限，失败会明确报告未安装。
- 提供安装/卸载脚本、日志位置与限制说明。

### 变更

- S0 的「以后自动帮我同步」现在会走对应平台的安装器，而不是只记录偏好。

## v1.5.6 — 2026-11-01

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md)

### 变更

- S0 首次同步选项明确区分：仅这次同步不安装自动更新；以后自动同步需要开启完全权限才能完成安装。
- 没有完全权限时，S0 明确说明自动更新未安装，不假装已完成；安装后实际更新仍由沙箱外定时任务执行。

## v1.5.5 — 2026-11-01

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, references/satellite-framework.md, scripts/check_updates.py, scripts/test_check_updates.py)

### 修复

- 解决 workspace-write 下状态目录不可写被误报为“锁被占用”的问题：默认状态目录不可写时自动 fallback 到 `%TEMP%\MemoFramework`，并尽量复制原 `sync_mode` / `last_sync`。
- 新增明确的 `error / state_dir_not_writable`；真实并发锁仍为 `busy / sync_in_progress`，两者不再混淆。
- 支持 `--state-dir <workspace>\.memo-state` 作为显式工作区状态目录；不要求用户开完全权限。

## v1.5.4 — 2026-11-01

影响面：memo-cardest(SKILL.md, README.md, CHANGELOG.md, references/satellite-framework.md, scripts/check_updates.py, scripts/test_check_updates.py)

### 修复

- 解决主链不能自动同步的问题：S0 同步现在会检查当前主技能仓库；仅在 git 工作副本、工作区干净、`main` 分支、GitHub HTTPS origin 且目标可 fast-forward 时更新。
- 主链更新后当前会话暂停，提示重启/新会话；当前会话不继续用旧 SKILL 混杂新脚本。
- 旧版本没有 host 自更新逻辑，需要先手动 `git pull` 一次完成 bootstrap，之后由 S0 接管。

## v1.5.3 — 2026-10-31

影响面：memo-cardest(SKILL.md, scripts/secret_resolver.py, scripts/test_secret_resolver.py, references/credentials.md)

### 修复

- 凭证读取不再只依赖进程环境变量：统一经 `secret_resolver.py` 读取进程环境、Windows 用户级环境、`%LOCALAPPDATA%\MaimemoSecrets` 与工作区 `.memo-secrets`，支持工作区沙箱。

## v1.5.2 — 2026-10-30

影响面：memo-cardest(README.md, references/satellites.md)

### 变更

- Memo 系列清单加入「卡跳跳 Memo-CardLink」，同步 README 系列表与 satellites。

## v1.5.1 — 2026-10-30

影响面：memo-cardest(README.md)

### 变更

- README 顶部增加「墨卡大师 · 专业制卡工作流」在线介绍页链接。

## v1.5.0 — 2026-10-28

影响面：memo-cardest(SKILL.md, README.md, references/batch-delete.md)

### 新增

- 批量删除交接流程：官方 OpenAPI 只创建/复用 `DELETE` 章节并把目标卡移入，回读核对后由用户在客户端手动删除该章；AI 不调用删除接口，不做不可逆删除。

## v1.4.11 — 2026-10-28

影响面：memo-cardest(references/satellite-framework.md)

### 变更

- 文档中的发布器名称由 `skill-publisher` 更新为 `maimemo-publisher`，与当前技能名保持一致。

## v1.4.10 — 2026-10-26

影响面：memo-cardest(SKILL.md, references/satellite-framework.md, scripts/check_updates.py, scripts/test_check_updates.py) / memo-txtimporter(SKILL.md, scripts/check_updates.py, scripts/test_check_updates.py)

### 修复

- 状态锁竞争不再误报 `state_lock_failed`：根因是加锁前读取被锁字节，Windows 强制字节锁直接抛 `PermissionError`。改为先用 `os.fstat` 判断文件大小，不读被锁区域。
- 锁获取增加 2 秒退避重试；仍被占用时返回 `status: busy` / `reason: sync_in_progress`，说明“另一个客户端/会话正在同步”，业务继续。
- 新增锁竞争回归测试；S0 与框架文档补充 `busy` 处理。

## v1.4.9 — 2026-10-25

影响面：memo-cardest(SKILL.md, references/txt-workflow.md) / memo-txtimporter(SKILL.md, scripts/finalize_txt.py)

### 修复

- G4 明确 TXT 教程块必须是普通 Markdown，不得用代码块包住；否则 GIF 不会渲染。

## v1.4.8 — 2026-10-25

影响面：memo-cardest(SKILL.md, references/txt-workflow.md) / memo-txtimporter(SKILL.md, scripts/finalize_txt.py)

### 变更

- TXT 路线改为强制调用 `memo-txtimporter`：G0 选中 TXT 后立即调用该技能；删除 cardest 本地的容器格式副本、`import_guide.py` 和 GIF 资产，不再本地兜底。
- G4 增加 TXT 交付自检：最终消息必须包含 `finalize_txt.py` 输出和 `交付自检：导入教程已附`。

## v1.4.7 — 2026-10-25

影响面：memo-cardest(SKILL.md, references/txt-workflow.md, scripts/import_guide.py, references/assets/import-flow-36b59d.gif, references/assets/import-dialog-36b59d.png)

### 修复

- TXT 交付必须附导入教程与动图：新增 `scripts/import_guide.py`，`references/txt-workflow.md` 与 `SKILL.md` 要求交付时运行并把四步 + GIF 绝对路径附在消息末尾，修复“只发文字步骤、没发动图”。

## v1.4.6 — 2026-10-24

影响面：memo-cardest(SKILL.md)

### 变更

- 合并重复的「必须用问题框」规则：S0 定义一次通用交互约束，G0/G1 改为引用；删除重复文字，保留全部实质规则（路线确认、key 持久化询问、G1 两问、未回答不推进）。

## v1.4.5 — 2026-10-24

### 变更

- `behavioral-evals.md` 新增 I–M 五个场景：已明确 API 不重复问路线、TXT 双图按资产回填、OCR 完成但下载失败、无搜索工具时的产品答疑、同名技能多副本。
- 判定边界同步覆盖新增场景；仍要求记录未执行项，不把新增评测当作已通过。

## v1.4.4 — 2026-10-24

### 修复

- 更新器把 `.git` 文件也视为 Git 工作副本（支持 linked worktree），不再只认目录。
- 调用支链时交代本次路线、会员状态与 S0 结果，避免支链重复初始化。

## v1.4.3 — 2026-10-24

### 变更

- 新增 MIT `LICENSE`，README 补 License 说明。

## v1.4.2 — 2026-10-23

### 修复

- 修正 G2 的表格参考链接：`Cognifair/maimemo-table` → `Cognifair/memo-table`（旧仓库停更，会把人引到过期内容）。
- README 安装清单补齐系列 6 个仓库，作为聚合安装入口。
- README 的「Memo 系列」表与 `references/satellites.md` 改由 `memo-series.json` 生成（`sync-series`），不再手写跨技能清单。

## v1.4.3 — 2026-10-24

### 变更

- 新增 MIT `LICENSE`，README 补 License 说明。

## v1.4.1 — 2026-10-23

### 变更

- 支链展示名统一为「**迁墨 Memo-Ankitransfer**」（`memo-ankitransfer` 的正式展示名），同步到 `references/satellites.md` 的 `name` 字段、`SKILL.md` 支链段落与 `README.md` 支链表。
- 支链 ID、`repository_url`、`version_url` 均未变，不影响已安装副本的同步与版本检查。

## v1.4.3 — 2026-10-24

### 变更

- 新增 MIT `LICENSE`，README 补 License 说明。

## v1.4.0 — 2026-10-23

### 新增

- 支链清单新增 `memo-ankitransfer`（Anki 图片挖空 → 墨墨图片遮罩，免导出直连本机 Anki，生成位置预览）；`references/satellites.md` 补入 `repository_url` 与已核验的 `version_url`，`allowed_version_hosts` 无需变更。
- `SKILL.md` 支链段落补充 Anki 支链的用途与边界：转换/预览不授权写卡，写入仍需目标牌组、章节与凭证，且逐张回读后才算交付。

### 变更

- `SKILL.md` 不再写死「三个支链」，同步范围以清单为准，避免新增支链后文案与实际不一致。
- `references/satellite-framework.md` 与 `README.md` 同步更新支链数量、GitHub 仓库与 `git clone` 安装示例。

### 核实

- 2026-10-23 实测 `https://raw.githubusercontent.com/Cognifair/memo-ankitransfer/main/version.json` 返回 `200` 与 `text/plain`，`id` / `version` / `updated_at` 字段齐全（`memo-ankitransfer` `v1.1.1`），按现有白名单可直接用于版本检查。

## v1.4.3 — 2026-10-24

### 变更

- 新增 MIT `LICENSE`，README 补 License 说明。

## v1.3.9 — 2026-10-23

### 修复

- G0 新增交付路线问题框：写卡/改卡前必须确认「官方 API」还是「TXT」，即使消息里提到“接入 API”也要确认一次；用户已明确回答或明确只要 TXT 时跳过。
- 不再靠“提到 API”直接推断路线，避免跳过 TXT/API 选择。

## v1.4.3 — 2026-10-24

### 变更

- 新增 MIT `LICENSE`，README 补 License 说明。

## v1.3.8 — 2026-10-23

### 新增

- G1 增加两个问题框提问：① 是否模仿用户牌组第一张卡的样式（可自由填写差异）；② 先按材料猜测章节切分，给 2–4 个基于实际结构的选项，并留一个自由填写项。
- 两个问题都要求使用交互式问题框；用户已说明或只做单张卡时跳过。

## v1.4.3 — 2026-10-24

### 变更

- 新增 MIT `LICENSE`，README 补 License 说明。

## v1.3.7 — 2026-10-19

### 修复

- 恢复首次同步提问的硬性要求：**必须用交互式问题框**，不得只写文字就结束回合或直接终止对话；文字提问仅在确实没有控件时使用。SKILL.md 与支链框架同步改回。
- 恢复 API key 写入用户环境变量的可执行方法（`setx` / 用户级环境变量 API），保留“不要回显”和“只配置本人 key”的约束；记录命令历史的环境提醒用户本人执行。
- 技能描述补回“开工先做启动同步（首次问三档）”。

### 测试

- 56 项离线测试保持通过（本次为文档与描述改动）。

## v1.4.3 — 2026-10-24

### 变更

- 新增 MIT `LICENSE`，README 补 License 说明。

## v1.3.6 — 2026-10-19

### 修复

- 保留首次开头三选一与等待选择；明确“不需要”为长期关闭，统一无回答时的规则。脚本不可用、状态损坏/被锁或保存失败时停止同步、继续独立业务，不重置授权、不反复提问。
- 凭证优先级改为本次明确指定的 key 优先，环境变量仅作默认；鉴权失败不自动回退旧账户。明确 TXT/本地制卡不再询问会员或读取凭证；安全保存凭证时不展开到命令记录。
- 更新显式选择清单指定的远端与分支，候选技能身份和版本匹配后才快进；更新后验证版本与 HEAD，避免跟随错误 upstream 或误报成功。
- 更新失败进入 `failed` 并返回 `partial`，Git 超时/不可用按支链报告。同步前验证状态可写并持久化消费一次授权；结束保存失败时返回实际同步结果，避免丢失已更新事实。
- 文档检查按交付路线执行，同一任务复用已核对文档；纯文本问答草稿不依赖平台文档。同步说明、界面提示和 README 保持一致。

### 验证

- 56 项离线测试通过，包含本地 Git 集成和状态异常回归，不访问真实账户。
- 新增 8 类制卡行为评测场景；本次独立执行首次初始化、状态读取失败、本地路线、凭证切换、限定条件与完整覆盖、批量续跑共 6 个模拟场景。完整枚举扩展与媒体场景留待执行；未进行真实账户写入、TXT 导入或客户端渲染验收。

## v1.4.3 — 2026-10-24

### 变更

- 新增 MIT `LICENSE`，README 补 License 说明。

## v1.3.5 — 2026-10-19

### 变更

- G0 明确**只能配置用户自己的 API key**：他人提供的、共享的、来源不明或疑似他人的 key，不得写入本机用户环境变量。
- 设置确认的问题框加入提醒：接错会操作到别人的账户；选项改为「是我自己的 key，设置」/「不用，仅本次使用」。

### 安全

- key 来源存疑时先停下确认；宁可只用本次会话，也不写入环境变量。

## v1.4.3 — 2026-10-24

### 变更

- 新增 MIT `LICENSE`，README 补 License 说明。

## v1.3.4 — 2026-10-19

### 新增

- G0 确认专业版并拿到 API key 后，用问题框询问是否写入用户环境变量 `MAIMEMO_TOKEN`；同意即设置，之后各会话直接读取，不再反复粘贴。
- 读取顺序固定为：用户级环境变量 → 本次提供的 key；环境变量存在时不再索要 key。

### 安全

- 设置只写用户级变量（`setx`、仅当前 Windows 用户生效），不回显 key；失败则本次继续用内存中的 key。
- 用户级环境变量是唯一允许的持久化位置，且必须经问题框明确同意；不得写入技能、状态、日志或 Git。

## v1.4.3 — 2026-10-24

### 变更

- 新增 MIT `LICENSE`，README 补 License 说明。

## v1.3.3 — 2026-10-19

### 修复

- 技能描述补上真实触发词：连接墨墨 API、改卡、牌组操作。此前“链接 API key + 改牌组卡片”这类请求匹配不到本技能，Agent 会绕过整个流程。
- SKILL.md 顶部明确适用范围：任何写卡/改卡/牌组/API 请求都必须先走 S0，用户没提技能名也一样。
- S0 增加兜底：脚本不可用时仍须询问同步授权；用户直接给 key 要求改卡也算业务任务；已经动手才发现漏做时立即停下补做并说明。
- 安装文档补充：克隆或升级后必须重启 Codex / WorkBuddy，客户端只在启动时扫描技能目录，运行中的会话不会热更新。

### 测试

- 43 项离线测试保持通过（本次为文档与描述改动）。

## v1.4.3 — 2026-10-24

### 变更

- 新增 MIT `LICENSE`，README 补 License 说明。

## v1.3.2 — 2026-10-19

### 变更

- 启动同步的首次授权询问**必须通过 Agent 的交互式问题框**（如 `ask_user_question`）发起，并让用户点选三档；不得只在正文写一句问题就结束回合，也不得直接终止对话。
- 用户未选择时不推进任何后续步骤；只有环境确实没有提问控件时，才退回文字提问并明确说明在等选择。

## v1.4.3 — 2026-10-24

### 变更

- 新增 MIT `LICENSE`，README 补 License 说明。

## v1.3.1 — 2026-10-19

### 修复

- `inventory` 新增 `git_checkout` 字段，逐个副本标明是否 git 工作副本。
- `sync` 遇到 `not_a_git_checkout` 时返回 `hint`，明确提示用 `git clone` 重装，不再静默跳过。
- 文档补充「安装方式：必须 git clone」：复制文件或解压 ZIP 装出来的目录永远不会自动更新。

### 测试

- 覆盖 `git_checkout` 报告与 `sync.hint` 提示。

## v1.4.3 — 2026-10-24

### 变更

- 新增 MIT `LICENSE`，README 补 License 说明。

## v1.3.0 — 2026-10-19

### 新增

- **启动同步（S0）**：每次业务任务的第一步先检查支链版本，再开始制卡。首次使用会先问三档：仅这次同步 / 以后自动帮我同步 / 不需要。
- `sync` 与 `sync-consent` 命令；`auto` 下对清单内支链执行 `git pull --ff-only` 更新。
- 三处留痕要求：`member:`（会员状态来源）、`docs:`（文档读取日期）、验收勾选结果。

### 变更

- SKILL.md 重排为 S0–G4 顺序关卡，支链政策压缩到文末，必读与按需分开。
- 用户提供墨墨 API key 即视为已开通专业版，不再重复询问。
- 主技能不再自动覆盖自己：发现新版本只报告，需用户明确要求。

### 移除

- 任务结束时的更新授权询问，以及 `complete` 的 `ask_update_consent` 分支。

### 安全

- 同步只走清单内已核实的 `repository_url`；工作区不干净、远端不符、非 git 仓库一律跳过。
- 旧状态里的 `auto_check=true` 不自动升级为自动同步（旧授权只查不写）。

### 测试

- 41 项离线测试通过，覆盖同步授权、更新跳过条件与 CLI 全链路。

## v1.4.3 — 2026-10-24

### 变更

- 新增 MIT `LICENSE`，README 补 License 说明。

## v1.2.1 — 2026-10-18

- `memo-table` 新增 `version.json`，三个支链均可做版本检查，`skipped` 不再出现 `version_source_unconfigured`。
- 文档同步说明三份清单的核验结果。

## v1.4.3 — 2026-10-24

### 变更

- 新增 MIT `LICENSE`，README 补 License 说明。

## v1.2.0 — 2026-10-18

- 修复 `install_source` 校验：接受 `github_public_repository` 并校验 `repository_url`（此前整份配置被拒、框架报错）。
- 版本清单接受 GitHub Raw 的 `text/plain`；接入三份清单并限定白名单 `raw.githubusercontent.com`。
- 扫描顺序改为运行副本优先，新增 `copies` 字段，修复版本误报。
- 「仅这次」落盘为 `pending_once`，不再依赖对话记忆。
- 39 项测试通过。

## v1.4.3 — 2026-10-24

### 变更

- 新增 MIT `LICENSE`，README 补 License 说明。

## v1.1.1 — 2026-10-16

- 文档与支链框架修订，发布 1.1.1。

## v1.4.3 — 2026-10-24

### 变更

- 新增 MIT `LICENSE`，README 补 License 说明。

## v1.1.0 — 2026-10-14

- 首个发布版本：制卡主流程、TXT / OCR / 表格支链说明、更新检查框架。
