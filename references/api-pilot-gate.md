# API 写前与扩量门禁

适用于 API v3 创建／修改正文。只读、纯移卡不触发。门禁不替代用户的写入许可，默认不会发 Markji 请求。

**批量交接不能删掉关卡。** 交接写清 G1 章节确认、「审材料」中命中的图像三档与表格样式、G3 写前清单及 G4 看图回执。估算与实测候选数分列；当章数或约定范围不一致时，先用原资料复核、请用户确认受影响范围，再建章／冻结，不把交接估算当既定事实。

1. **生成前冻结来源和题答。** 用 [G4 清单](api-visual-gate.md) 的格式，额外给根对象加 `"sources":{"卷A":"<原文件绝对路径>"}`，每卡加 `"source_id":"卷A"`。填原文件，不填中间 OCR／JSON；用户直接给文字可先原样保存本地。原卷为 Word 的必须按 [媒体审计](media-safety.md) 交原件及反向对账清单。执行：

   含 `update` 时，冻结前必须填 [原文覆盖清单](content-acceptance.md)，在下方 `stage` 前提交独立内容验收回执。未过门禁不可生成写前绑定。

   ```text
   python -B scripts/api_batch_gate.py freeze --plan visual-plan.json --out frozen.json
   ```

   图表方案必须在冻结前向用户确认并写入 `media_decisions`（以 `source_id` 为键）：插图填 `image_mode: original|upscale|redraw|mixed|omit` 和 `image_user_evidence`（实际用户回复及定位）；`mixed` 还填 `image_scope`。表格另写 `table_style` 和 `table_user_evidence`，不把选择图片档位当作选定表格样式。原 Word 表格填 `word_table_kind: data|layout_only` 和 `word_table_evidence`；有数据表即选 `data`。非 Word 的源图／表以及截图里的表，分别在适用卡声明 `source_has_figures: true`／`source_has_tables: true`。无图表不填。实际 Word 结构、原生 Pic、正文 array/table 也会触发相应检查。

   `frozen.json.media_review` 列出跨 ≥5 份不同 Word 原卷的相同原始 SHA 和低于 200 px 的图。转换后再运行 `python -B scripts/api_batch_gate.py media-review --journal journal.json --plan visual-plan.json`，它还会查跨卷复用的转换后 SHA 和实际 Pic ID：Word 包装字节不同也可能生成同一张图。写前对照原题复核这些对象并留审查证据；保留真图，字符还原原位文字，确认装饰才排除。重复与尺寸都不单独作为删除依据。

2. **校验整批计划，预览试卡。** 按固定 journal 建立同一目标牌组的全批计划，定稿（含媒体映射）后执行：

   ```text
   python -B scripts/api_batch_gate.py stage --journal journal.json --plan visual-plan.json --frozen frozen.json
   python -B scripts/check_txt_visual.py capture journal.json.g4/pilot.txt --plan journal.json.g4/pilot-plan.json --member pro --output pilot-shots --width 375
   python -B scripts/api_batch_gate.py approve-local --journal journal.json --report <report.json> --review <逐卡看图回执>
   ```

   有 Pic 加 `--media-manifest`。stage 检查全批题答锚点、原始 Word 来源和逐图去向，并选第一卡及各类风险（选择／图片／公式／挖空／长正文／老 Word）首例。实际看每张试卡的所有分段、图片内容与来源；缺证据则停。看图回执格式见 [TXT 门禁](txt-visual-gate.md)。需要修稿时保留坏证据并重做同一未写范围的新计划和 journal，不删除有历史的清单或篡改单卡身份。

3. **先交全批待写平台，再写入绑定的试卡。** 跟随 `api_batch.py next` 的 `prewrite_*` 阶段做[写前交接](creator-preview.md#写前交接)并获用户确认。`change_journal begin` 无有效全批检查平台、本地试卡实看回执或对非试卡提前写入均拒绝。写后 `UploadTask` 保存独立 GET 到 `journal.json.g4/snapshots.json`；默认用平台实际回读验试卡，用户要求原生客户端时换对应验收证据。已知存在的真实客户端故障单独报告。

   **检查平台（默认）**：按 `api_batch.py next` 的命令截图，逐张打开每面、挖空状态与每段 PNG，按原料核对图片、换行、源码露出、裁切和题答；不打开墨墨，不请用户代截图。报告不是实看回执；渲染失败、未识别结构、缺图或证据过期均不得放行。有 Pic 时传 `--media-manifest`。通用 `--verified-subset`、写前报告和全量报告都不能替代这次试卡取证。

   ```text
   python -B scripts/check_api_visual.py capture --expansion-pilot --plan visual-plan.json --journal journal.json --snapshots journal.json.g4/snapshots.json --output preview-pilot-shots --width 375
   python -B scripts/api_batch_gate.py approve-preview --journal journal.json --plan visual-plan.json --txt <evidence_txt> --report <report> --review preview-pilot-review.json --width 375
   ```

   按 [TXT 回执格式](txt-visual-gate.md) 记录实看结果，另抄 capture 的 `api_binding_sha256` 与 `api_pilot_get_sha256`；`plan_sha256` 用 capture 投影出的试卡清单哈希。回执绑定试卡集合、真实身份、写记录和独立 GET 正文；其他卡继续写或同内容重读不使它过期。通过后仅给出「检查平台试卡视觉验收通过 · 真实客户端未验」，不能声称验过牌组列表、线上媒体或学习端交互。没有全量 G4 不算交付。

   **真实客户端（可选）**：入口加 `--pilot-review-mode client`，打开已登录墨墨牌组列表和逐张试卡；验证列表能打开、图是正确内容、无异常大字／裁切／遮挡。分别报告列表和卡面。验完保存 `schema:1`、`surface`（`markji_web_signed_in`／`markji_mobile`／`markji_desktop`）、`reviewer`、`deck_list`（含 `deck_id`）及按绑定顺序的 `cards`（各含 `key`、`card_id`、`chapter_id`）。列表及每卡还需 `verdict`、`checked_at`（带时区且不早于回读）、`observation`、`png` 和 `png_sha256`。有异常不得放行。本地截图不作为原生证据。

   ```text
   python -B scripts/api_batch_gate.py approve-client --journal journal.json --receipt native-pilot-review.json
   ```

4. **扩量仍使用原 journal。** 写入适用的余量后按 G4 全量截图、逐卡看图和 `verify`，再用 `deliver.py` 交可访问的检查平台链接。`UploadTask.finish()` 分开报告 `all_verified`、`visual_delivery` 和 `creator_handoff`。先旧后新的修复也不可用旧截图代替。没有写前清单的历史批次仅只读补验，报告 `guarded_delivery:false`；不得补造时间、重发或从相同正文猜卡 ID。

   不另建「排除试卡」批次，也不用 `--skip-pilot` 决定是否重发。根据原 journal 稳定键及状态挑选 `planned`；`verified` 不重发，`written`／`uncertain` 只读核验。

所有证据留本地。试卡图片触发 `strong_upscale`／`viewport_dominant_image` 时，需要对照源图确认，不按尺寸一刀切；箭头、小图标和真实长插图可有合理用途。官网牌组列表是不同层，单卡 PNG 不能覆盖该检查。
