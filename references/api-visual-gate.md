# G4：API 创建／修改后的逐卡视觉验收

仅验有正文变更的目标，不替代 API 授权、`UploadTask`、变更清单、数量／顺序核对或原生客户端。纯移动不要求重验未修改正文。

在 DSH 会话直接运行 `capture`／`verify`，Memo Studio 自动显示独立的「AI视觉检查」进度，不计入上传或 GET 回读；截图完成只表示待看图。

**半写批次先取证**：给 `capture` 和 `verify` 都加 `--verified-subset`，输入仍是**原整批计划、journal 和现有独立 GET 快照**。只包含已 verified 且有快照的卡；`card` 是取证序号，`original_card` 和稳定键保留原定位。回执另绑定输出的 `api_original_plan_sha256`。子集通过仅返回 `subset_reviewed`（退出 3，`guarded_delivery:false`），报「已验 X／原批 Y」；不会签全批回执，无须为凑齐视觉检查继续写。正式交付仍去掉该参数，按全批验收。

新写入先走 [试卡和扩量门禁](api-pilot-gate.md)；有绑定时 `UploadTask` 自动保存独立 GET，不需传路径。默认写后试卡用 `--expansion-pilot` 抓图、`approve-preview` 放行；正式全量验收不用该参数，仍按本页 `capture → 逐卡实看 → verify`。旧已写入任务的人工补验不能伪造成写前门禁。

1. 写前按 [TXT 视觉清单格式](txt-visual-gate.md) 独立保存题／答锚点；每项加 API 清单中的稳定 `key`，`chapter` 固定为取证标签 `API 回读取证`（真实章节由回读校验绑定）。顺序与变更清单中的 create/update 一致。先跑 `python -B scripts/check_api_visual.py check-plan "<清单>"`，记下生成前哈希。
2. 按 [回读规范](change-journal.md) 与 [上传模块](upload-progress.md) 操作。给本任务分配新的 `snapshots.json`；`task.verify(key, fresh_get_callback, visual_snapshots=path)` 将本次 GET 的归一化正文一并写入这份文件。不得照抄计划、写响应或旧缓存。已 verified 但没保存快照时只重做独立 GET，不复发写请求。真实错章／错卡、回读不一致或范围不全均阻断；尚不能确认身份的写入不得自动重发。
3. 用相同的原清单与当前回读证据抓图：

   ```text
   python -B scripts/check_api_visual.py capture --plan <计划> --journal <变更清单> --snapshots <GET快照> --output <证据目录>
   ```

   若回读正文含 `[Pic#ID/…]`，加 `--media-manifest <images.json>`，把本次引用的 ID 映射到已核对的本地原图。格式、目录限制和复用方法见 [TXT 图片取证](txt-visual-gate.md#本地图片取证)。无需为取证重发写请求，不要按牌组媒体总数下载；优先复用当前批次 ID 已匹配的本地文件。有缺项时查报告 `mediaReferences` 和 `findings`，只补缺失的实际 ID。大批可加 `--jobs 2`（1–4）。

   输出 `awaiting_visual_review` 时由 AI 直接看图，不询问用户、也不等用户查看。取证 TXT 只用于渲染，不是导入文件。队列按卡号列出稳定键、牌组／章节／卡片 ID、正文 SHA-256 和 PNG。按 TXT 约定打开每张、每面、每个挖空与分段。若出现红字、图片未解析、截断、错面或漏正文，保留证据；仅在授权覆盖修复时另建 update 任务，保留原卡 ID，不重建、不冒充续传。

   批量修复时，依次传 `--journal 原批次 --journal 修复批次`（可多次）。修复清单必须以先前已核实正文为基线，只更新原卡。最后一次修复写入后，对**全部**原目标重做独立 GET：改过的在最后对应的修复清单中 verify，没改过的在原清单中 verify，使用同一份已完成的 `snapshots.json` 供取证。门禁拒绝替换目标、基线不符、回读早于修复或只验子集；无需重发未改的卡。发现自己的错误另留反馈 Markdown。
4. 按 TXT 回执规范写逐卡记录，并复制 capture 输出的 `api_journal_sha256` 和 `api_snapshots_sha256` 到回执。最后运行：

   ```text
   python -B scripts/check_api_visual.py verify --plan <计划> --journal <变更清单> --snapshots <GET快照> --txt <evidence_txt> --report <截图报告> --review <逐卡回执>
   ```

仅接受 `verify` 的本地 `pass`，其他情况区分写入结果和视觉结果。截图默认读取上次验证通过的官网组件，不联网刷新；组件缺失时按 [TXT 视觉验收](txt-visual-gate.md) 单独刷新。主动联网失败后的自动回退、语法版本不是 3、回读正文与临时容器冲突、本地图片缺失／解码失败／未完整入镜都不能放行。选择题须逐卡核对题面、选项与答案标记；学习端可点击、选后状态和答案隐藏，以及同一 Pic ID 的线上加载，与本地结论分开报告为「未验」，不会单独卡住本地门禁。当前卡面来自本地挂载的官网 Web 组件；不声称已打开生产成品窗口、验过线上媒体或手机学习端。报告与快照只保存在当前任务，不对外发送。
