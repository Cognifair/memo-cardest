# 长任务脚本约定

适用于任何会持续读接口、批量更新或上传的脚本，不限于媒体上传。

## 必须

### 1. 单实例锁

同一个工作目录/任务只允许一个进程。

```python
from single_instance import single_instance, AlreadyRunning

try:
    with single_instance(WORK / "job.lock"):
        main()
except AlreadyRunning:
    raise SystemExit("BLOCKED: another instance is already running")
```

不要用“先判断文件是否存在、再创建”的自制锁；进程崩溃后会留下脏锁。用 OS 文件锁，进程退出自动释放。

### 2. 启动第一行立刻输出

脚本一开始就打印：

```text
[fix] pid=... work=... journal=missing
```

不要等所有卡片 GET 完才输出第一行。否则日志 0 字节会被误判为“没启动”。

### 3. 心跳

每处理 N 张/每 5–10 秒打印一次：

```text
[fix] 12/260 cards · last=... · journal=...
```

输出后 `flush=True`。

### 4. 重跑前先查进程

启动相同脚本前必须检查：

```powershell
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'fix_pic\.py' }
```

有进程就不要再启动。日志为空 ≠ 进程没跑。

API 写卡必须由实际发请求的 worker 调用 `UploadTask.execute_write`；按牌组持有机器级 OS 锁，跨 journal、工作目录与任务注册表也不并发。不要让 driver 代持锁，或只调用 `change_journal begin` 后裸发 HTTP。

止损先运行 `python -B scripts/write_guard.py request-stop --deck-id <目标牌组ID>`。worker 不再开始下一笔，已在途的请求可能完成或仍未知。记录 driver 和子进程 PID／父 PID；用 `Win32_Process` 的命令行及父子关系核对，包括 `python3.12.exe` 等名字，不能只等 driver 退出或只查 `python.exe`。随后运行同一脚本的 `status` 并独立盘点；**没确认旧 writer 和在途请求前，不报告「已止损」**。如需强制终止，仅针对核实属于本任务的进程树，事后重新查。只有续写获授权、进程与在途结果已核对，才运行 `clear-stop`，原 journal 接续，未知结果不重发。

### 5. 分块不等于可并行

```text
--limit 40 是单进程分块
不是“开两个 --limit 40 并行”
```

### 6. 可中断任务必须能按块恢复

适用于可能跨运行时限的批量操作；小任务不另造分块清单。

- **先冻结全批范围。** 在写入前持久化同一根任务、账户和牌组/章节、按顺序的稳定键与每块范围；验证块不重叠、不漏项。给 journal / registry 与任务级 OS 锁固定路径。默认在同一根 journal 上顺序处理，不为每次 `--limit` 新建任务，也不能用「从第 N 行继续」替代稳定键。
- **每块可独立核验。** 每次写前保存 `begin`，收到结果更新同一 journal，写后对块内各目标独立 GET；记录每块的稳定键、GET 取证位置及未核验项。块证据引用 journal 和实际回读，不另设一套会覆盖逐卡状态的计数。读取任务也须持久化逐块产物与身份对账。
- **到时限前在块边界停。** 先落盘并关任务、释放锁；下一次使用同一计划。异常中断时从 ledger 复核：`verified` 不重写，`written` 或已知目标的 `uncertain` 只做独立 GET 对账，未知 ID 或冲突先停该项。只有仍为 `planned` 的项按原授权执行；明确拒绝的重试仍走原流程，不能把未知结果改回 `planned`。
- **全批验收仍是全批。** 核对所有原始稳定键和回读结果；缺块、`skipped` 或尚未核验不得报全批完成。涉及正文变更的视觉回执仍按 G4 汇总全部目标；后续修复后按 G4 刷新全批 GET，不能拿各块历史截图直接拼成新回执。

## 推荐结构

```text
启动 → 拿锁 → 立即打印首行
→ 读 journal / 生成计划（心跳）
→ 逐块写 + 独立 GET + 落盘（心跳）
→ 到时限前或完成时 close → 释放锁
```

## 失败处理

- `AlreadyRunning`：直接退出，不要再起一个；
- 日志长时间无输出：先查进程和 journal，再决定是否停；
- 进程崩溃但锁文件还在：正常，OS 锁已释放，下一次可重新拿；
- 不要删除 `.lock` 来“修复”，除非确认没有进程持有。
