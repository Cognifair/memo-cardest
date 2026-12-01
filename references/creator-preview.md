# 最终稿检查平台交接

- API：待写批次准备完成后、正式批量写入前，用实际待写正文按目标章节和顺序生成仅供预览的本地 TXT。不为预览调用写接口，不改正文；遇到 TXT 分隔冲突就报告无法完整预览。写入后的独立回读及视觉验收照旧。
- TXT：用即将交付或导入的同一份最终 TXT，链接随文件交给制作者；若由 agent 执行导入，先交链接再提交。改稿后重新载入核对。

运行 `node scripts/markji-preview/markji-preview.cjs "<本次预览TXT>" "<本次预览目录>" --serve`。后台只绑定本机，跨回复保持存活。核实返回的 URL 可达且预载的是本批全量定稿，再交可点击链接；有侧栏就打开。离线快照或不支持的媒体须注明。无法启动或用户访问不到时，明确标为交接未完成，可附现有截图或 TXT，不猜链接、不公开服务。

不必每张试卡都开平台；最终交接也不等于制作者已经确认、获得写入授权或 AI 门禁通过。分别回归 API 待写批次和 TXT 最终稿：即便用户没主动要求开平台，也应在提交前收到预载本批的链接。

## 交付收尾（全量验收后）

```text
python -B scripts/deliver.py api --journal <journal.json>
python -B scripts/deliver.py txt <最终TXT> --plan <清单> --report <报告> --review <逐卡回执>
```

带图时传验收用的 `--media-manifest`，TXT 使用与 `verify` 一致的 `--width`。API 批次按 `api_batch.py next` 的 `handoff` 命令执行；旧回执没有最终稿绑定时用原证据重跑 G4 `verify`，不重写卡。API 最后预览的是已写入后独立回读的正文，不沿用写前链接。

把 `final_message` 带入交付回复，并附应交付的文件。CLI 会验证预载正文及图片哈希、在本地保存交接回执；它不能代发聊天消息。平台没就绪只报 `handoff_pending`，按日志排查后重跑本命令；不重写卡、不跳过验收、不猜链接。Memo Studio 的通知不是实际手机客户端验收。图片未验不是已证实的卡片错误，也不是图片验收通过。

## API 任务级交付

在批量写入前，从独立源材料清单提取整项任务的目标和有序稳定键（包括尚未就绪的题），例如 `{"schema":1,"deck_id":"目标牌组ID","keys":["paper-1#q1","paper-1#q2"]}`。不要从已写入的 journal、截图或回读结果反推总范围。

```text
python -B scripts/deliver.py freeze-task --plan <任务计划.json> --out <任务范围.json>
python -B scripts/deliver.py task --scope <任务范围.json> --journal <批次A/journal.json> --journal <批次B/journal.json>
```

单个 journal 同样可以用任务命令。各批先完成原 G4 和 `deliver.py api`，只显示「批次完成」；任务命令核对范围、目标牌组、卡 ID 去重和每批有效回执及链接。缺任何键、证据过期或平台不可达，均不能报任务完成。全齐时输出一个本机检查平台总入口（多批按批次跳转），把 `final_message` 放进最终回复；只有该步骤才向 Memo Studio 报 API「任务完成」。没有原 journal 的历史卡只能只读补验，不能伪造回执、重写卡或把它们计成受门禁保护的交付。
