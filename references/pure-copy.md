# 同牌组原样复制（copy）

“把这些题单独复制到一个新章节，原卡保留”走这里。限单牌组、一个已确认的新空章、v3、每张源卡一次。只换章节和卡 ID，正文、题答、选项、分组、语法和媒体不变。移动保留原 ID，按 move；跨牌组走[合并](merge-decks.md)。要编辑、重传媒体、重新拆卡、无完整源快照或不能核对媒体时，改走普通创建 G4；混合任务拆批或整批走 G4。不能改写已开始的 create 日志。

原样复制没有新稿，不做写前检查平台和逐卡视觉签收，不转换旧回执。源批次 v1/v2 都不作放行依据。提前说明复制会新增卡、保留原卡，需逐卡读取和核对媒体；移动不会新增卡。用户另要真实客户端检查时单独执行并报告，不能拿程序核对替代。

## 执行顺序

1. 照常做 S0、凭证规则、只读盘点和[章节确认](chapter-confirmation.md)。列出牌组、源章、题号清单、数量、顺序、目标章名和保留原卡。建章本身也须先获授权；建好后核对 ID、名称、为空。若用户只授权建章，不得写卡。
2. 使用独立批次目录和 scripts/copy_batch.py。按下列接口由受支持的业务适配器提供读取；不从题号猜 ID，不把本地旧稿或 POST 响应当 GET。
   
```python
import copy_batch
from upload_example import upload

path = batch / "journal.json"
scope = copy_batch.freeze(
    path, task_id=task_id, account_alias=alias, deck_id=deck_id,
    chapter_id=target_id, chapter_name=target_name,
    selection=ordered_rows,  # [(稳定 key, 源章 ID, 源卡 ID), ...]
    fetch_source=adapter.fetch_source, preserve_order=True)
```

3. 运行 `python -B scripts/api_batch.py next --batch <批次目录>`。核对 journal 的源清单与 copy-scope.json（含有序清单指纹、目标及数量）。只有用户已明确授权该范围写入（含试卡）才登记；范围变化重新确认。保持原有上传脚本检查、进度注册、牌组锁和停写规则。

```python
copy_batch.approve(path, confirmed_scope, write_authorized=user_authorized,
                   fetch_chapter=adapter.fetch_chapter)
report = upload(path, adapter, session_id=session_id)
```

4. 适配器沿用 UploadTask 的 execution_plan 和 classify。fetch_source / fetch_copy(deck_id, card_id) 每次独立 GET，按[清单](change-journal.md)返回五字段，另附 media_sha256：按正文 Pic/Audio/Sound/Voice 引用出现顺序返回实际媒体字节的 SHA-256 小写列表，重复也保留；无媒体可省略。不得以 ID 哈希、期望值或源文件冒充副本媒体。遇到无法识别或无法读取的媒体停下。create_copy(expected) 只提交冻结的目标和原正文，返回供 classify 解析的创建结果。fetch_chapter(deck_id, chapter_id) 独立取全分页，返回 deck_id、chapter_id、chapter_name、count、按实际顺序的 card_ids。
5. 首张试写前重取源卡，试写后独立 GET 一致才扩量。后续每张同样核验。异常即停，已写只读对账，不盲重发；改稿重新走 G4。续接先查 next，沿用原 journal 和任务身份，不重建批次。仅缺章节证据时调用 `copy_batch.audit(path, adapter.fetch_chapter)`，不再写卡。
6. 全量成员、卡数、顺序核对通过且 next 为 delivered 后，交付 copy-audit.json（源→副本、内容及媒体哈希、逐卡回读、章节实测）。仅用户明确不要求顺序可在冻结时设 preserve_order=False，仍核对完整成员和数量。异常时给出 journal 中的 key、状态和差异，章节异常看审计记录。复制交付独立于正文批次平台，不宣称做过视觉验收。
