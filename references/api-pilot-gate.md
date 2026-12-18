# API 写前与扩量门禁

适用于 API v3 创建／修改正文。只读、纯移卡不触发。[纯复制](pure-copy.md)只做首张创建和独立回读试验，不跑正文视觉队列。门禁不替代用户的写入许可，默认不会发 Markji 请求。

**批量交接不能删掉关卡。** 交接写清 G1 章节确认、「审材料」中命中的图像三档与表格样式、G3 写前清单及 G4 看图回执。估算与实测候选数分列；当章数或约定范围不一致时，先用原资料复核、请用户确认受影响范围，再建章／冻结，不把交接估算当既定事实。

1. **生成前冻结来源和题答。** 用 [G4 清单](api-visual-gate.md) 的格式，额外给根对象加 `"sources":{"卷A":"<原文件绝对路径>"}`，每卡加 `"source_id":"卷A"`。填原文件，不填中间 OCR／JSON；用户直接给文字可先原样保存本地。原卷为 Word 的必须按 [媒体审计](media-safety.md) 交原件及反向对账清单。执行：

   含 `update` 时，冻结前必须填 [原文覆盖清单](content-acceptance.md)，在下方 `stage` 前提交独立内容验收回执。未过门禁不可生成写前绑定。

   ```text
   python -B scripts/api_batch_gate.py freeze --plan visual-plan.json --out frozen.json
   ```

   图表方案必须在冻结前向用户确认并写入 `media_decisions`（以 `source_id` 为键）：插图填 `image_mode: original|upscale|redraw|mixed|omit` 和 `image_user_evidence`（实际用户回复及定位）；`mixed` 还填 `image_scope`。表格另写 `table_style` 和 `table_user_evidence`，不把选择图片档位当作选定表格样式。原 Word 表格填 `word_table_kind: data|layout_only` 和 `word_table_evidence`；有数据表即选 `data`。非 Word 的源图／表以及截图里的表，分别在适用卡声明 `source_has_figures: true`／`source_has_tables: true`。无图表不填。实际 Word 结构、原生 Pic、正文 array/table 也会触发相应检查。

   `frozen.json.media_review` 列出跨 ≥5 份不同 Word 原卷的相同原始 SHA 和低于 200 px 的图。转换后再运行 `python -B scripts/api_batch_gate.py media-review --journal journal.json --plan visual-plan.json`，它还会查跨卷复用的转换后 SHA 和实际 Pic ID：Word 包装字节不同也可能生成同一张图。写前对照原题复核这些对象并留审查证据；保留真图，字符还原原位文字，确认装饰才排除。重复与尺寸都不单独作为删除依据。

2. **写前全量视觉核验一次。** 运行 `python -B scripts/api_batch_gate.py stage --journal journal.json --plan visual-plan.json --frozen frozen.json`。保留第一张及各类风险试卡键。试卡包含在[全批核验](review-v2.md)中，不另行截图。保留原始清单和旧签收，不删除已写记录。

3. **试写和扩量。** 按 `api_batch.py next` 的 `prewrite_*` 指令看图、验收、交检查平台，取得用户授权后只写绑定试卡。用 UploadTask 保存独立 GET，按 [回读门禁](api-visual-gate.md) 执行 `reconcile --pilot`。比对通过后才能在授权范围内继续原批。不能拿写入响应或部分回读解锁。旧冻结批次标记 legacy 并保留既有试卡回执约束。

   **真实客户端（可选）**：入口加 `--pilot-review-mode client`，打开已登录墨墨牌组列表和逐张试卡；验证列表能打开、图是正确内容、无异常大字／裁切／遮挡。分别报告列表和卡面。验完保存 `schema:1`、`surface`（`markji_web_signed_in`／`markji_mobile`／`markji_desktop`）、`reviewer`、`deck_list`（含 `deck_id`）及按绑定顺序的 `cards`（各含 `key`、`card_id`、`chapter_id`）。列表及每卡还需 `verdict`、`checked_at`（带时区且不早于回读）、`observation`、`png` 和 `png_sha256`。有异常不得放行。本地截图不作为原生证据。

   ```text
   python -B scripts/api_batch_gate.py approve-client --journal journal.json --receipt native-pilot-review.json
   ```

4. **扩量仍使用原 journal。** 写入适用的余量后全量独立回读，执行 `reconcile`，只复审异常卡，再用 `deliver.py` 交可访问的检查平台链接。`UploadTask.finish()` 分开报告 `all_verified`、`visual_delivery` 和 `creator_handoff`。先旧后新的修复也不可用旧截图代替。没有写前清单的历史批次仅只读补验，报告 `guarded_delivery:false`；不得补造时间、重发或从相同正文猜卡 ID。

   不另建「排除试卡」批次，也不用 `--skip-pilot` 决定是否重发。根据原 journal 稳定键及状态挑选 `planned`；`verified` 不重发，`written`／`uncertain` 只读核验。

所有证据留本地。试卡图片触发 `strong_upscale`／`viewport_dominant_image` 时，需要对照源图确认，不按尺寸一刀切；箭头、小图标和真实长插图可有合理用途。官网牌组列表是不同层，单卡 PNG 不能覆盖该检查。
