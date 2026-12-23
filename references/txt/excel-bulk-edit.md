# 官网 Excel 批量修改已有卡

适用 `txt-manual` / `txt-script` 的原位改卡。保留 `card id`、章节、行顺序和未改正文；官网说明同 ID 保留学习数据，Excel 导出不能核验学习数据。不用 OpenAPI，不走 TXT 新建、删除或挪卡。普通 `prepare` 只改正文并保留媒体；要换已有图才走 [Excel 换图试点](excel-image-replace.md)，不重问路线。非专业版按 1800 UTF-16 单元校验已改正文，不截断、不用新建替代修改。

以下命令相对 MC4 根目录。先核对账号设置页可唯一匹配的稳定文字、已有牌组和要修改的卡片范围。不要让用户提供登录密码、验证码、Cookie 或 API key。账号标识用于官网可见文字匹配，批次仅记录其哈希。完整导出含未修改的卡，原件和工作目录仅本地保留，不公开或对外传递。

## 1. 只读取原表、冻结范围

```text
python -B scripts/txt/cli.py bulk-edit export --target-name "已有牌组准确名称" --account "账号标识" --out export-dir
```

复用与 TXT 导入相同的独立 Chrome 配置和跨文件夹查找；同名请追加已确认的 `--target-url`。尚未登录时由用户手动登录。打开编辑页「批量修改 → Excel 导出」。输出未被重存的 `original.xlsx`、`export.json` 和本地 `cards.json`。手动路线由用户下载；两条 TXT 路线如果已拿到原始 Excel，都直接登记原件（不启浏览器、不改变已选路线）：

```text
python -B scripts/txt/cli.py bulk-edit attach 原始导出.xlsx --target-name "已有牌组准确名称" --target-url "https://www.markji.com/deck/editor/实际牌组ID" --account "账号标识" --out export-dir
```

核对目标、实际章节、卡 ID 和现有正文。先从用户要求／原件写出独立的预期覆盖和保留项，再逐卡定稿，不从候选反推验收计划。当前识别官网下载的「数据列表」及 `card id / chapter name / card content` 三列；无法识别就停，保留样本另查。禁止自行改列、排序、增删行或把 Excel 另存后当原件。

## 2. 只改指定正文，交检查平台

若本批要替换已有图，先走[换图准备](excel-image-replace.md)生成候选；下方检查平台和第 3 步同样适用。

以 `cards.json` 的完整原正文为 `before`，逐条给出 `after`。改动清单只包含要更新的卡，重复、未匹配、旧正文不一致、清空或超长会拦截。

```json
{"schema":1,"edits":[{"card_id":"原导出中的真实卡ID","before":"原完整正文","after":"改后完整正文"}]}
```

```text
python -B scripts/txt/cli.py bulk-edit prepare export-dir --edits edits.json --out edit-dir --member free
```

- `original.xlsx` 是未改基线；`modified.xlsx` 是唯一拟上传文件。其元数据和表结构仍是原表，只替换选中正文单元格。`batch.json` 固定账号哈希、牌组页面、全部卡数和本批改动范围。
- `preview.txt` 仅用于检查平台。取证顺序为 `prepare` 输出的 `preview_order`；独立清单中的预览章节填 `Excel 待改卡`，实际卡 ID、原章节记在 `source_ref`。用各卡的原正文、源材料和具体要求逐项对账；不要为过预检重写未要求改变的卡面。
- 定稿后由 AI 直接在 Memo-Cardest 中按 G4 对 `preview.txt` 全量取证、逐卡实看、核对原件并签实际回执。手动和脚本相同；不问用户是否验收，不等用户打开卡面。有原图时用同批实际素材；素材或渲染未核实不伪签。用 `deliver.py txt ... --purpose xlsx-edit --bind-input <edit-dir>/batch.json --bind-input <edit-dir>/modified.xlsx` 交接同批链接。先发链接和修改范围，**只在要上传时等用户对当前牌组和改动明确确认**。刚选路线、用户发了截图、第三方上传界面打开或回执存在均不是确认。

## 3. 上传一次，独立回读

```text
python -B scripts/txt/cli.py bulk-edit check edit-dir --receipt xlsx-edit-handoff.json
python -B scripts/txt/cli.py bulk-edit apply edit-dir --account "账号标识" --receipt xlsx-edit-handoff.json --commit
python -B scripts/txt/cli.py bulk-edit readback edit-dir --account "账号标识"
```

`check` 不打开浏览器；`apply` 仅在脚本路线且用户已确认后运行。打开 Chrome 前和选文件前核对活平台、定稿字节与目标；重新导出核对牌组全部行，发现中途改卡或不是原牌组就停，重导、重审。即使当前官网有二次确认，仍在选文件**之前**过门禁。不要和别人同时编辑同牌组；官网 UI 没提供事务锁，基线检查不能消除并发窗口。

**选文件不等于提交。** 官网「批量修改 → Excel 导入」选入同一份 `modified.xlsx` 后，会弹出「导入牌组」，显示「检测到已修改 N 张卡片，是否要导入该修改?」，不显示文件名，最终按钮是「导入」。脚本只在这一个确认窗内对上本批改动张数，再核对账号、目标、卡数和同稿回执，然后只点一次。不认识弹窗、张数不符或复核不通过时不点，只读核查；`apply` 区分 `confirmation_clicked`、`confirmation_not_clicked` 和 `unknown`，以独立回读结果判定正文是否一致。

手动路线不用 `apply`：确认后交同一份 `modified.xlsx`，由用户在该牌组选入并核对弹窗的改动张数，再点一次「导入」。上传前也应重新导出核对全表基线；账号、牌组、基线或改动张数不符就停。只交本地 Excel 成品时，照常验收并交同稿链接，不询问上传确认或提示立即上传。

官网显示成功不是验收。重新打开同一编辑页，重新导出比对总卡数、顺序、卡 ID、章节、已改正文及未改正文。用户手动上传后也可按约定进行只读回读。超时、部分一致、导入行为不明或回读失败时，保留原表和 `upload-attempt.json`，报告写入未确认；只读 `readback`，不删除标记或重发。回读不能证明移动端视觉、音视频播放或学习记录状态。
