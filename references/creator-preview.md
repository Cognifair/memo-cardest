# 最终稿检查平台交接

三条路线顺序相同：**全批定稿 → AI 按来源逐卡实看并通过 `verify` → 同稿检查平台链接交给用户 → 如要上传/写入，先核对本批范围、目标和操作已获授权**。AI 不询问是否验收；只交成品、用户自行导入或不看平台均照做，链接供自愿查看，无须用户打开或签收视觉验收。可先交明确标为未验的预览／草稿，但不配本批导入指引；稿件变更后重新验收。仅选路线、脚本回执或官网预览通过都不是上传授权。

按下方用 `deliver.py` 复验截图与实看回执，启动并确认本机平台确实预载同批稿件，才能交链接。平台只绑定本机；有侧栏就打开，用户访问不了时停在待交接。离线快照、学习端互动和线上媒体未验须如实标注。直接运行渲染器 `--serve` 只是预览诊断，不会生成可供写入脚本使用的回执。

## 写前交接

```text
python -B scripts/deliver.py txt <最终TXT> --plan <清单> --report <报告> --review <逐卡回执> --purpose txt-import
python -B scripts/deliver.py api-prewrite --journal <journal.json> --report <报告> --review <逐卡回执> --width 375
```

- TXT 即使用户自己导入也交同稿链接；手动只交 G4 通过的文件及说明。交付教程时将 `handoff` 路径传给 `scripts/txt/cli.py deliver --receipt`，不得用结构校验代替。TXT 脚本提交用 `scripts/txt/cli.py import-txt --receipt <handoff>`。未交接、链接不可达、TXT 字节变化或无本批导入授权时，不能运行提交。
- Excel 改卡也用逐卡 G4；取证稿只是正文投影，不用于 TXT 导入。用 `deliver.py txt <批次>/preview.txt --plan <清单> --report <报告> --review <逐卡回执> --purpose xlsx-edit --bind-input <批次>/batch.json --bind-input <批次>/modified.xlsx`。绑定牌组、改卡 ID 和定稿 Excel；先交链接、确认本批上传，再将 `handoff` 交给 `scripts/txt/cli.py bulk-edit apply`。手动路线确认后交同一份 Excel 由用户导入。
- API 由 `mc4.py next` 读取全批待写稿（从 journal 真实定稿按目标章节和顺序投影），引导取证、看图、交接；第一笔试卡也要先发链接并核对实际写入授权。普通新增已明确委托本批导入时，发链接后继续，不要求再答「批准」。缺新章 ID 时先按[普通新增规则](api-workflow.md#普通新增沿用原任务)交本地预览，建章取得真实 ID 后仍用 API 写前绑定。旧写入记录允许只读核对，不能拿写后回执替代写前回执。
- APKG / 新 API 媒体：真实引用生成前，用本地素材做全批预览，核对媒体与最终卡片的归属、位置和原始内容。用 `deliver.py txt ... --purpose apkg --bind-input <模板> --bind-input <APKG>`（多个包按上传顺序各传一次），或 `--purpose api-media --bind-input <待上传媒体>`（逐个按固定顺序绑定）。先给链接、确认资产范围再上传。该预览不是可导入成品；拿到实际标签/ID 后，重新验收最终正文、交新链接，再确认正式导入。APKG 操作走 [TXT 媒体中转参考](txt/web-media.md)；自定义 API 媒体上传在发请求前调用 `deliver.require_asset_upload(receipt, projection, files)` 并独立核对授权。

**第一行先发 `final_message` 中的可点击链接**，再附文件或询问尚缺的实际授权。已获目标、范围、操作明确的同批授权则发链接后继续，不等用户签收。只要本地成品就到此结束，不问导入。`preview_ready` / `chat_delivery:pending` 只证明平台与稿件匹配。查当前会话的公开回复，漏发立即补；平台过期用原证据重启，不重写卡。不得把附件、命令输出、面板就绪、用户说“写入”当作已经发过链接。

## 交付收尾（TXT 只交文件／API 写后全量验收）

本地成品也指定 `--purpose txt-import` 绑定完整容器和网页粘贴稿，不代表允许导入。旧的无用途 `handoff.json` 仅作预览，按原证据重跑下方命令，取返回的 `txt-import-handoff.json`。只交文件不要调用导入命令。

```text
python -B scripts/deliver.py api --journal <journal.json>
python -B scripts/deliver.py txt <最终TXT> --plan <清单> --report <报告> --review <逐卡回执> --purpose txt-import
```

带图时传验收用的 `--media-manifest`，TXT 使用与 `verify` 一致的 `--width`。API 批次按 `mc4.py next` 的 `handoff` 命令执行；旧回执没有最终稿绑定时用原证据重跑 G4 `verify`，不重写卡。API 写后必须核对独立回读正文；同稿经核验可复用原地址，但最终回复必须再给一次当前链接。

把 `final_message` 带入交付回复，并附应交付的文件。CLI 会验证预载正文及图片哈希、在本地保存交接回执；它不能代发聊天消息。平台没就绪只报 `handoff_pending`，按日志排查后重跑本命令；不重写卡、不跳过验收、不猜链接。Memo Studio 的通知不是实际手机客户端验收。图片未验不是已证实的卡片错误，也不是图片验收通过。

## API 任务级交付

在批量写入前，从独立源材料清单提取整项任务的目标和有序稳定键（包括尚未就绪的题），例如 `{"schema":1,"deck_id":"目标牌组ID","keys":["paper-1#q1","paper-1#q2"]}`。不要从已写入的 journal、截图或回读结果反推总范围。

```text
python -B scripts/deliver.py freeze-task --plan <任务计划.json> --out <任务范围.json>
python -B scripts/deliver.py task --scope <任务范围.json> --journal <批次A/journal.json> --journal <批次B/journal.json>
```

单个 journal 同样可以用任务命令。各批先完成原 G4 和 `deliver.py api`，只表示本批平台就绪；任务命令核对范围、目标牌组、卡 ID 去重和每批有效回执及链接。缺任何键、证据过期或平台不可达，均不能报任务完成。全齐时输出一个本机检查平台总入口（多批按批次跳转），把 `final_message` 放进最终回复。没有原 journal 的历史卡只能只读补验，不能伪造回执、重写卡或把它们计成受门禁保护的交付。

Memo Studio 0.1.37 起可在当前任务面板直接打开已核验的本机入口。`studio:registered` 仅指已登记；面板在当前轮次核对助手是否发出最终链接。面板不可用时仍须交链接。不得要求用户打开页面、截图或回复作为送达证明。
