---
name: memo-cardest
description: 墨卡大师 Memo-Cardest，把学习材料拆成墨墨记忆卡（Markji），设计题型与正文，经官方 API、TXT 文件或 TXT 加官网 APKG 中转（图片、音频）交付；也处理改卡、牌组、批量删除（DELETE 章）及表格、OCR、卡跳跳、Anki 支线路由。也用于墨墨语法实验、公式排版和视觉效果探索。正式制卡开工先做启动同步。用户说墨卡大师、Memo-Cardest、MC4、Memo_Card_Maker、Memo-TXT、墨记文档导入、墨墨制卡、墨记制卡，或要求 TXT 容器、官网导入、连接墨墨 API、修改牌组卡片时使用。TXT 的制卡工作流统一由 MC4 管理，细节按需读取内置参考。不用于墨墨背单词；仅 OCR 或文档转换使用 memo-ocr。
metadata:
  version: "4.1.10"
---

# 墨卡大师 Memo-Cardest v4.1.10

调用 `$memo-cardest`。制卡、改正文和可导入 TXT **只有一条主流程**。读完本页，进入每一步前读表中对应参考，按实际证据推进。用户说“只要 TXT”“我自己导”“不用给我看”仍需验收。

**视觉实验（随时可用）**：检查平台也是你的眼睛。遇到不确定的语法、样式组合、公式或跨屏布局，主动用最小 TXT 跑 `python scripts/playground.py experiment.txt`，用看图工具打开宽窄卡截图，对照预期修改再看；零报错不等于视觉正确。[实验指南](references/visual-playground.md)。纯实验不建正式批次、不写卡；实验不能替代 G4。

**正式开工或接手正文批次**：先运行 `python -B scripts/mc4.py next --batch "<批次目录>" --startup`，自动核对 S0；多批加 `--task-dir "<本次任务目录>"`。将 `s0.status` 记入同批 [delivery-route.json](references/batch-next.md) 的 `sync`。后续去掉 `--startup` 只读重查，按 `stage` 和 `next.action` 继续，不重问已确认项。命令不代签、不写卡、不判断聊天授权；已有写入或结果不明先独立回读，禁止重发。

| 顺序 | 现在要做什么 | 不能继续的情况 |
|---|---|---|
| S0 [启动同步](references/series-sync.md) | 正式业务只做一次，先于 G0；异常说明后继续独立工作 | `needs_consent` 等选择；当前技能已更新先重开会话 |
| G0 [路线与账号](references/card-intake.md#g0) | 「做记忆卡」加材料且未选交付方式：先确认会员，再单独问对应的导入选项，等答复后才问样式、目标牌组或分章。已明确选路不重问；明确只交文件时不问导入、不读凭证 | 未选不默认交 TXT；现有稿件不算选择。仅选路线不授权。API 读密钥前先读[凭证规则](references/credentials.md)，失败不换账号 |
| G1 [范围与材料](references/card-intake.md#g1) | 认原件，先核页序再读多页正文；一次盘点图、表。需要选样式时先发模版库 HTML 预览，再询问。实际导入且目标未定时，按[目标牌组](references/card-intake.md#目标牌组)分路线提问：OpenAPI 只问「导入的牌组名称是？」；仅网站导入提供「新建牌组」。确认切法，校验 `chapter_plan.json` | “按章节”不够明确；未确认不生成。原位改卡保留原 ID 和归属，不重切章 |
| G2 [核对文档](references/card-design.md#g2) | 按路线实读最新语法、API 文档，记实际日期 | 缺适用文档只做草稿 |
| G3 [拆卡与设计](references/card-design.md#g3) | 从来源独立保存清单；按题型读 `memo-designer` 规范，逐项对账。公式另过 [G3.5](references/formula-cards.md) | 不从成稿倒推；API 改卡先过[内容验收](references/content-acceptance.md) |
| G4 [验收与交付](references/card-delivery.md) | AI 全量逐卡实看 → v2 每批最多 10 张即 verify 归档 → 发同稿检查平台链接 → 按本批授权写入并独立回读。[OpenAPI 普通新增](references/api-workflow.md#普通新增沿用原任务)不另问建章或写卡批准；[TXT 脚本普通新增](references/txt/cli-contract.md#普通新增沿用本批导入任务)也不另问中转、建章或最终导入批准，仍先[确认账号](references/txt/cli-contract.md#同批账号确认) | 结构通过不算验收。缺证据、平台失效或脚本账号未确认，不写入。只交文件发链接后结束 |

修稿先归档观察，整稿重新核对，只重截变化或缺图的卡，只看队列中缺有效观察的卡。`preview_ready` 不代表用户已收到链接；核对公开回复含 `final_message` 的可点击链接。写后回读差异未解决不放行，最终回复再附核对后的链接。只报告实际检查和未验证项。

## 按任务选参考

- [后台定时同步](references/auto-update.md)：技能后台同步按用户要求处理。官网渲染器另在首次取证返回 `preview_update.schedule: ask` 时询问一次，不阻塞制卡；有 `preview_notice` 或更新警告须告知用户。S0 的自动同步在开工时执行，无需安装后台任务。

- [TXT 新建](references/txt-workflow.md)：内置能力，含旧称 Memo-TXT。只查现有文件结构读[容器格式](references/txt/container-format.md)，运行 `python -B scripts/txt/cli.py lint <TXT>`，只报行号、问题与统计；只问导入用 `guide`。这两种不启动制卡或访问账号。修成可导入成品则另存并走主流程。
- [原位改卡](references/txt/excel-bulk-edit.md)：TXT 路线用官网 Excel；仅换已有图需要中转，按原位换图规则。新卡需上传图或音频才走 [APKG](references/txt/web-media.md)，先验本地投影并交链接，回填后重新验收成稿。
- [OpenAPI 正文](references/api-batch-entry.md)：试卡也算写入，写前冻结任务范围、登记 [UploadTask](references/upload-progress.md) 和 [journal](references/change-journal.md)，自定义写脚本须过 `check_api_write_script.py`；试卡回读通过后才可扩量。读接口先读 [API 流程](references/api-workflow.md)。
- 仅官网[建空牌组或改名](references/web-deck-management.md)、[原样复制](references/pure-copy.md)、[同章重排](references/reorder-cards.md)、[合并牌组](references/merge-decks.md)按各自专用流程，不当作普通新稿。**批量删除先完整读 [DELETE 章](references/batch-delete.md)**，确认预览后只移卡，用户手动删除；禁止删除接口或改正文模拟删除。
- 整项委托先读 [AUTO](references/auto-mode.md)，不替用户选导入路线或授权写入。功能咨询读[能力地图](references/capability-map.md)；首次使用提示和特殊路线边界见[路由说明](references/task-routing.md)。
- OCR、图表、Anki、互链或答疑先读[支链交接](references/task-routing.md#支链与更新)，核对 inventory 后按需加载对应技能，继承 S0 和路线。云端 OCR 另需授权。

## 维护时才读

设计行为验证前读[评测](references/behavioral-evals.md)。三端同步后运行 `python -B scripts/mc4.py check-sync`，详见[核验说明](references/batch-next.md#三端核验)。维护和离线测试不启动 S0。

<!-- memo-maintenance:begin -->
**维护收尾**：实际修改本技能文件并验证后，结束前调用 `maimemo-publisher` 执行本地 Beta 升版与同步；冲突就报告阻塞。只读排查、普通业务不触发，同批重试不重复升号，也不授权推送。
<!-- memo-maintenance:end -->
