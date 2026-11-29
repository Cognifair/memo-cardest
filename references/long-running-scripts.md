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

### 5. 分块不等于可并行

```text
--limit 40 是单进程分块
不是“开两个 --limit 40 并行”
```

所有分块共享同一个 journal/registry，并行会抢锁、重复建 journal。

## 推荐结构

```text
启动 → 拿锁 → 立即打印首行
→ 读 journal / 生成计划（心跳）
→ 逐块写（心跳）
→ close → 释放锁
```

## 失败处理

- `AlreadyRunning`：直接退出，不要再起一个；
- 日志长时间无输出：先查进程和 journal，再决定是否停；
- 进程崩溃但锁文件还在：正常，OS 锁已释放，下一次可重新拿；
- 不要删除 `.lock` 来“修复”，除非确认没有进程持有。
