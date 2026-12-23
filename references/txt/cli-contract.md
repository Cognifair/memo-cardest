# CLI 契约

MC4 内置 TXT 模块提供以下稳定入口；不要临时拼 TXT 容器或在 skill 里另写校验器。

```text
python -B scripts/txt/cli.py lint <TXT> [--require-answer-line]
python -B scripts/txt/cli.py validate <TXT> [--member pro|free] [--require-answer-line]
python -B scripts/txt/cli.py deliver <TXT> --receipt <txt-import-handoff.json> --member pro|free [--no-guide]
python -B scripts/txt/cli.py guide
python -B scripts/txt/cli.py web-media --help
python -B scripts/txt/cli.py import-txt <TXT> --target-name <牌组名> [--target-url <编辑链接>] [--member pro|free] [--check-only]
python -B scripts/txt/cli.py import-txt <TXT> --target-name <牌组名> [--target-url <编辑链接> | --create-target] --commit --receipt <txt-import-handoff.json>
python -B scripts/txt/cli.py bulk-edit --help
```

- `lint`：结构校验；成功退出 0，失败退出 1；
- `validate`：结构、字数、章节与卡数统计；失败退出 1，成功仅表示结构通过，必须继续 G4。旧 `finalize` 为此命令的别名。
- `deliver`：仅接受 [G4 同稿交接](../creator-preview.md) 的 `txt-import` 回执。重新核对稿件、张数、粘贴稿和活平台后输出链接与交付说明。用户明确不要教程才加 `--no-guide`。失败不交付；不提交官网。
- `guide`：只打印教程并复制 GIF 到当前工作目录；
- `lint`、`validate`、`guide` 不联网、不读取 token、不替用户导入。
- `web-media` 是独立的联网页面流程，依赖 Playwright 和 Chrome，使用手动登录的独立浏览器配置，见 [web-media.md](web-media.md)。不改变既有离线命令。
- `bulk-edit` 是已有卡的 [官网 Excel 导出与回写](excel-bulk-edit.md)；`plan-images` / `prepare-images` 见 [换图试点](excel-image-replace.md)，都只做本地准备。独立于 `import-txt`，不新建、删卡、移章或读取 API key。未明确上传或回执不匹配就停。
- `import-txt` 接收 UTF-8 成品 TXT，文件头与目标牌组名称必须一致。复用独立 Chrome 配置；未登录时由用户手动登录。默认只定位已有牌组并核对网页预览张数，不提交；`--no-wait` 预览后退出。不走 APKG 或 OpenAPI。
- `--check-only` 不启 Chrome；不带 `--receipt` 时完全离线，带回执时另核对本机检查平台，可用于手动交付前核对。脚本 `--commit` 必须传 Memo-Cardest `deliver.py txt --purpose txt-import` 生成的 `--receipt`；核实原始 TXT、回执同目录的已验 `web-paste.txt`、张数和预载同稿的活平台。在打开 Chrome、建目标、最后点击前拒绝缺失/过期回执。AI 先完成逐卡验收并交同稿链接；用户授权本批实际导入后才运行 `--commit`，不要求用户先看链接，回执本身不是授权。
- 不提取首行标题，保留原稿正文标签和批内同名卡，标签能否导入仍由官网预览和回读验证。官网在空牌组不显示「卡片数」；只有读到完整桌面牌组摘要的更新时间、且其中确实没有卡数项时，才以 0 张作为基线。加载未就绪、摘要折叠或卡数不可读均不按 0 处理。已有卡的牌组先在独立编辑页导出基线；同题面但正文不同允许追加，已有完全相同正文则在点击前停下。基线读取失败会明确报告尚未提交。
- 展开「批量制卡」后先等「从文本导入」可见；未展开时只重试一次菜单，不重试最终导入。提交前核对预览张数，只点一次导入。提交后重新打开同一牌组，用官网保留语法的 TXT 导出核对总数和有序正文；已有牌组还会比对导入前正文，确保只能定位到一处新增批次。同名卡的答案交换、缺失或重复不能通过。创建、提交或回读结果不明时先查牌库／目标牌组，不重跑。正文回读不代表客户端渲染通过。

## 目标牌组选项

纯 TXT 和 APKG 中转共用。用户已明确最终目标时不重复问；否则在唤起登录前问「这批卡片导入哪里？」：

1. **我来新建一个牌组，自动取名**：AI 根据材料拟一个名称，已有合适的文件头名称就沿用。无需用户自己起名；在登录前告知拟用名称和本次写入范围。查到同名时停止确认，不自行改名、并入或覆盖。
2. **导入你现有的牌组，名字告诉我就好**：请用户给准确名称或编辑链接。用名称查到唯一匹配才继续；有多个同名时再请用户给文件夹或具体编辑链接，不猜选。

两项指的是最终收卡的目标；APKG 中转牌组不是导入目标。使成品 TXT 文件头与确认的目标名称一致，只改文件头也要重新校验与绑定最终文件的验收，不复用旧哈希的回执。只预览不需要提交授权；选择目标、建牌组、上传 APKG、正式导入分别以用户实际授权为准。

同稿平台交接且用户明确授权「创建同名空牌组」和「正式导入」后，可一次运行 `import-txt <TXT> --target-name <牌组名> --create-target --commit --receipt <回执>`。两项缺一不可；`--create-target` 不能与 `--target-url` 同用。该路线先查同名，再复用 内置的建牌组能力。只要求先看预览时不授权新建；没有目标时只交本地检查平台。

若前一轮已创建目标但未完成导入，先只读核对牌库和卡片。确认未写入且仍获授权时，用该牌组准确的 `--target-url` 进入已有目标流程，不再传 `--create-target`。提交结果不明则先核查，不自动重试。

## 手动登录后自动继续（试点）

只在当前阶段视觉验收、检查平台交接、目标牌组和写入授权都已确认后启动。最终 TXT 在已带 `--receipt --commit` 的命令追加 `--handoff-account <账号设置页的完整稳定标识>`；中转上传在 `--apkg-receipt --fill-only` 命令上追加，不同轮提交。标识不是手机号、密码或验证码；不要把凭据放进命令。新建目标仍需明确授权和 `--create-target`。

打开全新可见 Chrome，由用户在官网手动登录。脚本只在同一会话的官网账号设置页核对唯一、可见的精确文字；不能匹配就不写入。通过后不要求用户再点一次，在上传 APKG、新建目标和点最终导入前各自重新核对。找不到稳定标识时停步，不能以昵称猜测、仅凭登录成功或跳过校验继续。关闭临时 Chrome 后不复用本次登录态；不和 `--profile` 或 `--headless` 一起用。此参数不替代视觉回执，也不授权提交。

## 禁止

- 不手写 `###` / `===` / `---` 以外的替代分卡符；
- 不临时写脚本“拼 TXT”；
- 不以 `guide` 或结构检查代替本批 `deliver`；
- 不把未通过的 lint 结果说成交付完成。
