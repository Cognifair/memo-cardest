# 官网 APKG 中转与媒体引用回填

用于同一墨墨账号内，把 APKG 中的图片、音频经官网原生导入取得的引用，原样复用到新 TXT 卡片。不请求 OpenAPI、Cookie 或密码，不直接调用站点内部接口。不要把普通 TXT 交付或预览许可当作上传/提交许可。

## 准备

- 使用已安装的 Python Playwright 和 Chrome。普通 TXT 离线命令不依赖它们。独立 Chrome 配置默认沿用应用数据目录 `Memo-TXT/MarkjiBrowserProfile`，用于复用旧入口保存的登录态；它只是兼容目录名，不是独立技能依赖。用户已有独立配置时，可用全局参数 `--profile <路径>` 复用；不要传入日用 Chrome 的配置目录。若看到登录或验证码，交给用户处理。
- 输入是已打好的 APKG（每包严格小于 80 MB），或同账号已存在的中转牌组编辑页地址，或其「保留语法」导出的 TXT。此功能不生成 APKG、不切包。
- 中转卡第一行只写唯一编号，如 `IMG_001` 或 `AUD_001`，每卡放一个对应媒体。跨包不能重复编号，APKG 文件名也不能重复。目标 TXT 中用 `{{IMG_001}}`、`{{AUD_001}}` 标出位置；图片占位从行首独占一行。只复用导出里的完整原生 Pic/Audio 标签，不猜 ID、不改大小写。
- 沿用已选 TXT 手动/脚本。手动路线由用户操作官网上传/导入、交回保留语法的导出；脚本新卡按[本批导入任务](cli-contract.md#普通新增沿用本批导入任务)核对操作范围，两个阶段仍各自验收、先交检查平台。确定准确目标及同一墨墨账号，不替用户挑同名牌组，不读取 API 凭证。

## 命令

从技能目录运行；涉及用户文件的参数用绝对路径：

```text
python -B scripts/txt/cli.py web-media [--profile <独立配置>] login
python -B scripts/txt/cli.py web-media plan --template <模板TXT> --target-name <准确牌组名> --out <本地媒体预览TXT>
python -B scripts/txt/cli.py web-media [--profile <独立配置>] run --apkg <APKG> --template <模板TXT> --target-name <准确牌组名> --run-dir <新结果目录> --apkg-receipt <apkg-handoff.json> --fill-only
python -B scripts/txt/cli.py import-txt <新结果目录/filled.txt> --target-name <准确牌组名> --commit --receipt <txt-import-handoff.json>
```

1. **上传前。** `plan` 生成不可导入的本地投影，`MemoLocal_IMG_…` 映射到与 APKG 逐项核对过的本地图（交 Memo-Cardest `--media-manifest`）；音频检查资源和位置，线上播放另验。对照原材料逐卡实看，通过主技能 `deliver.py txt ... --purpose apkg --bind-input <模板TXT> --bind-input <APKG>` 交检查平台；多包按上传顺序重复绑定。如果中转在本批明确委托内，说明会建临时牌组后开始，不另请批准。缺回执、模板/包变更或平台不可达，脚本不会唤起 Chrome 或上传。
2. **只中转并回填。** `--apkg` 实际创建中转牌组，必须与 `--fill-only` 同用；不预览、建最终目标或提交 TXT。上传前按 [CLI 契约](cli-contract.md#同批账号确认)，首次由用户在对话中确认官网账号。已有中转可用 `--source-url` 或 `--source-name` 取导出；已有 `--exported-txt` 加 `--fill-only` 可全离线回填。输出完整容器 `filled.txt`、日志和本次下载的原始导出。该阶段出现同名或结果不确定时先查牌库，若已有中转按地址续办；不要重传。
3. **回填后重新验收再导入。** 对实际生成的完整 `filled.txt` 跑 `validate`，逐卡复核真实标签与本地图，再用 `--purpose txt-import` 交同稿检查平台。手动由用户点；脚本在本批已有导入委托时，由 `import-txt` 预览、提交并独立回读，不另请批准。明确新建最终目标时用 `--create-target` 并入最终导入，不提前建组，见 [CLI 契约](cli-contract.md#目标牌组选项)。只委托中转则不提交。

兼容的 `web-media run` 官网预览不授权提交；`draft-web-paste.txt` 不是 Cardest 的已验收粘贴稿。复用现有中转时仍可用 `web-media run --commit --final-txt <上一轮filled.txt> --receipt <txt-import-handoff.json>`；本轮重新回填的字节必须与上一轮已验稿一致，且按同批规则复核账号，仅有确认事件时才提问，不支持 `--headless` 提交。此兼容模式仍按题面预检、去重、卡数及题面/媒体标签回读；需要完整正文回读或复杂标题用 `import-txt`。可用 `--verify-range N-M` 核对已知精确范围。提交或回读结果不明先只读核查，不重试。

不猜 ID、不删中转牌组，不假定跨账号复用或删除后资源仍有效。切换登录会话用独立浏览器配置，由用户本人登录。

## 验收边界

按名称定位现有牌组时，脚本逐个切换「我的牌库」的文件夹，等待列表加载后精确匹配；同名结果不自动选择，请提供准确的编辑页 URL。

已在真实官网验证自动选择和确认单图 APKG、导出含语法 TXT、按编号回填、预览、提交，并另行只读导出核对题面及图片标签。上传、题面回读、媒体标签一致、图片显示和音频播放分别报告，不互相替代。
