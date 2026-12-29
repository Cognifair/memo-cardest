# MC4 批次下一步

从 MC4 目录运行，批次用绝对路径。正式开工或接手时加 `--startup` 自动核对 [S0](series-sync.md)；同一任务含多批时再加 `--task-dir "<本次任务独立目录>"`。先处理授权或重启提示，再将实际的 `s0.status` 记入 `delivery-route.json` 的 `sync`。

```text
python -B scripts/mc4.py next --batch "<批次目录>" --startup
```

`--startup` 会按偏好读写同步状态或更新技能，不写批次或卡片，不能与 `--offline` 或 `status` 合用。后续用 `next` 或 `status` 只读检查：

```text
python -B scripts/mc4.py next --batch "<批次目录>"
```

同批只维护一份 `delivery-route.json`。检查器从这份记录和该批已有文件计算下一步，不创建目录、不签回执、不发账户请求；仅在核对活平台时访问本机回环地址。已有写入或不确定结果优先核实原始回执，禁止根据“缺文件”重新发起写入。

## 读取结果

- 读 `stage`、`missing` 和 `next.action`。`next.argv` 若存在，是建议的本地命令参数数组；核对本步前置条件后才执行。完成后仍查同一批次。退出码 2 或 `status: blocked` 表示需先处理冲突、异常或核对证据；0 表示成功得出下一步，不表示已交付。
- `stage: route` 且有 `next.question` 时，是尚需核对的那一道 G0 问题（`header`、`id`、`question` 与 `options`）。确认本批答复确实缺失后逐字提问，等真实回答，不先问样式、目标牌组或分章。只有会员答复时不填 `delivery`。脚本只检查记录是否齐全，不能核实聊天中是谁说的，也不代替操作授权。
- `delivery_ready` 仅针对普通 TXT 交接。`preview_ready`、`*_handoff_ready` 只表示对应平台可用，`write_authorization: not_checked` 表示脚本未判断聊天授权，不表示需要另弹批准题。实际交链接、核对本批委托、试卡与写后验证按 [G4](card-delivery.md)。
- 仅检查已有 TXT 结构或只问导入步骤用内置 `lint` / `guide`，不启动新批次。合并、删除、挪位、建空组和改名按[专用流程](task-routing.md)。

## 任务记录

例：用户明确只要文件、已说明非专业版，S0 实际关闭：

```json
{"sync":"off","delivery":"txt-file","delivery_evidence":"这次只要本地 TXT","operation":"new","member":"free","char_limit":1800}
```

逐步记录真实选择、范围及证据，不复制样例当确认，不存凭证。`sync` 记本批实际结果 `off / done / partial / busy / error`；`needs_consent` 先等选择。错误说明后可以做独立工作。[G0](card-intake.md#g0) 只确认了会员时，可先保存 `member` 和对应的 `char_limit`，暂不填 `delivery`；续跑只问该会员对应的路线。`delivery` 只取 `openapi / txt-manual / txt-script / txt-file`；`txt-file` 不是默认值，必须同时有 `delivery_evidence`（用户明确只交文件的最短必要原话）。旧记录缺原话时，先查同批历史，查不到就请用户选，不删除或重生成已有稿件。`operation` 取 `new / edit`，原样复制另用 `copy`。每个独立批次一份记录，多批共用的预览或任务范围文件仍留原处。

1. **新建 TXT**：按 [TXT 路线](txt-workflow.md) 补齐 `style`、`source_review`、`docs.tutuji`、`design_ref`、`txt_transport` 与建卡前的 `plan_sha256`。`chapter_plan.json` 与 `visual-plan.json` 放批次根。`plain` 读 `final.txt`，`apkg` 读回填稿。公式核对最终文件后记 `formula_checked_sha256`。
2. **API 正文**：新批次先记 `source_review`、新建时的样式和章节计划、`docs.openapi` / `docs.tutuji` 实读日期和 `design_ref`。按 [API 批次](api-batch-entry.md) 使用原计划、冻结文件和 journal。已有冻结或台账按其真实进度续跑，不回退到重新建批；没有路线记录的历史 API 批次标 `legacy_route`，人工核对原始确认和证据，不能重签。既有 `--prewrite-report`、`--pilot-report`、`--preview-report`、`--visual-report`、`--visual-txt`、`--pilot-review-mode client` 仍有效。对新 API 媒体先按 [资产交接](creator-preview.md) 验收，回填后再走正文批次。
3. **已有卡原位修改**：TXT 路线记 `operation: edit`，用 [官网 Excel](txt/excel-bulk-edit.md)。原始导出默认 `export-dir/`，准备结果默认 `edit-dir/`，可用 `export_dir` / `edit_dir` 指向批次内的其他目录。原表、改稿、清单和 `preview.txt` 必须匹配；不另问切章。记录原卡范围与保留项、`source_review`、`docs.tutuji` 和 `design_ref`，有公式时核对投影后记 `xlsx-edit_formula_sha256`。指定 `target_name` 时必须匹配。
4. **媒体中转**：记 `txt_transport: apkg`、准确的 `target_name` 和按上传顺序列出的 `packages`（如 `["assets/01.apkg"]`，相对批次或绝对路径）。按 [中转参考](txt/web-media.md) 在 `media/` 放 `template.txt`，投影用 `preview.txt`；若含公式，核对后记 `apkg_formula_sha256`。只给文件不上传。已有导出可记 `reuse_relay: true` 离线回填。中转结果默认 `run/filled.txt` 或根目录 `filled.txt`，同时有两份须用 `--txt` 选定。`media_dir` / `run_dir` 可改为批次内目录。中转已尝试记 `relay_attempted: true`，没有结果时只核对，不重传。回填后回到根目录验最终稿。
5. **Excel 换图**：`edit + apkg` 先按[原表换图](txt/excel-image-replace.md)核对 `plan-dir/image-plan.json` 和 `relay-template.txt`，投影仍放该目录的 `preview.txt`。`run/` 使用 `export-001.txt` 等原始中转导出，不能把 `filled.txt` 当成新卡导入。最终验收对象仍为 `edit-dir/modified.xlsx`。

每个 G4 阶段在相应目录（新建成品用批次根，Excel 用改稿目录，中转用模板目录）独立放 `visual-plan.json`、`shots/preview-*/report.json`、`review.json`。计划必须在生成该阶段稿件前独立建立。`--report` / `--review` 只指定当前阶段；必要时传 `--width`、`--media-manifest` 和 `--offline`。各阶段的链接和视觉回执不得互换；新卡中转与最终导入的操作范围按[本批委托](txt/cli-contract.md#普通新增沿用本批导入任务)核对。

手动提交前记 `submission: attempted`，中断或不确定记 `uncertain`，已提交记 `submitted`。脚本路线不要手填 attempted，保留 none：普通 TXT、媒体最终导入、Excel 由程序在写入前独占登记 `upload-attempt.json`。建组也属于尝试。中断、回读不一致、材料或证据变化都进入 `readback_only`，禁止重传；完整匹配才到 `readback_verified`，仍需核对客户端与交接。用独立导出来核对实际结果，另报显示与播放状态。下一步命令不替代实际回读，不清除尝试记录。旧 `api_batch.py` / `txt_batch.py` 是兼容入口，新任务统一从 `mc4.py next` 进入。

## 三端核验

```text
python -B scripts/mc4.py check-sync
```

在本机维护环境执行。默认按 `.agents/skills`、`.codex/skills`、`.workbuddy/skills` 核对，也可重复三次 `--root <技能根>`，第一份为基线。读取 MC4 系列清单，核查各仓身份、版本、标题和界面名称，逐路径对比 Git 跟踪和非忽略文件的 SHA-256。扫描独立 Memo-TXT 入口（含改名的备份目录）及界面配置，核验七条旧命令的转发目标。三端均未安装旧命令也允许；部分缺失报差异。退出码 0 表示本机文件一致，2 时查看 `errors`。只检查，不更新、不推送，也不代表运行中的会话已经重载。
