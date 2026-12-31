# 后台定时同步（可选）

[开工同步 S0](series-sync.md) 的第二项会保存 `auto` 并在正式任务开始时检查、按条件更新技能。**不需要安装定时任务**。用户只选了第二项或说“以后自动帮我同步”，按 S0 继续即可。

希望不开客户端时也更新，才另行安装用户级后台任务。它每 6 小时运行一次，完成后退出。macOS 还会在加载时运行，安装脚本会立即启动一次。已注册不代表已更新。

## 先查现状

在已核实的 MC4 目录运行 `python -B scripts/check_updates.py status`，读 `state.sync_mode`，再按下方对应平台查询系统任务。只查询或排查时不改设置。

- **明确要求安装**：确认用户要持续同步，沿用已有 `auto`。未设置或已关闭时，说明长期同步也会在开工时生效；按用户明确的选择运行 `python -B scripts/check_updates.py sync-consent auto`。`once` 只用于一次开工同步，不能用于后台更新。不要把查询、关闭或仅选择 S0 第二项当作安装请求。
- **已注册**：核对任务名称、运行脚本及周期；匹配则复用。安装器会替换同名任务，来源不符时先核实，不覆盖。安装需要写入用户目录及注册系统任务的权限。缺权限、脚本失败或查询不到时如实报告，不把保存偏好当作安装成功。
- **明确要求卸载**：只移除对应的系统任务，复查已注销。保留开工偏好，除非用户同时要求关闭。将偏好改为 `off` 也不会移除系统任务。
- **验收**：安装或卸载后重新执行查询，区分“查无任务”和“查询失败”。核对命令退出码与系统记录。用户问实际更新结果时，再查日志里的各根目录执行结果。

## Windows

查询 `MemoCardestSync`，查看执行路径和每 6 小时的重复间隔：

```powershell
schtasks /query /tn MemoCardestSync /fo LIST /v
```

安装（仅明确要求时）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\windows\install_sync_task.ps1
```

卸载（仅明确要求时）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\windows\uninstall_sync_task.ps1
```

运行脚本：`%LOCALAPPDATA%\MemoCardest\sync-if-agent.ps1`。日志：`%LOCALAPPDATA%\MemoCardest\sync.log`。

## macOS

查询 LaunchAgent，核对加载状态、脚本及 `21600` 秒的间隔：

```sh
launchctl print "gui/$(id -u)/com.cognifair.memocardest.sync"
```

安装（仅明确要求时）：

```sh
sh scripts/macos/install_sync_agent.sh
```

卸载（仅明确要求时）：

```sh
sh scripts/macos/uninstall_sync_agent.sh
```

任务文件：`~/Library/LaunchAgents/com.cognifair.memocardest.sync.plist`。运行脚本：`~/Library/Application Support/MemoCardest/sync-if-agent.sh`。日志：`~/Library/Logs/MemoCardest/sync.log`。

## 范围

后台脚本依次检查 `~/.agents/skills`、`~/.codex/skills`、`~/.claude/skills`、`~/.workbuddy/skills`。缺少 MC4 更新器的根目录跳过；其余用各自的 `check_updates.py --root <根目录> sync` 检查主技能和已安装的系列支链。它不代替 S0 的 `sync --series`，也不沿用 S0 的任务缓存。更新后重开会话加载新版。

## 官网渲染组件

此任务与技能同步互相独立。Windows 首次在线取证成功后，如果未安装且未问过，在聊天中询问一次 `preview_update.question`。不答复不安装，不阻塞取证。先查 `-Status`；只有收到明确同意且任务缺失才用 `-Install`，随后复查确为 `installed`。默认每天 04:00，用户另有要求可在初装时指定 `-At HH:mm`。已有任务沿用既定时间；来源或状态不明先报告，不覆盖。用户拒绝时只用 `-Decline` 记录偏好，不卸载已有任务。

按需选择参数：`powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/windows/refresh-preview-task.ps1 -Status`，将末尾参数换成相应选项。

`MemoCardestPreviewRefresh` 仅在登录时运行。手动更新用 `node scripts/markji-preview/markji-preview.cjs --refresh-cache`。失败保留旧快照并尝试 Windows 通知，相同错误每天最多一次。查看 `%LOCALAPPDATA%/MemoCardest/preview-refresh.log` 和渲染缓存内 `refresh-errors.jsonl`；未恢复的失败另记 `refresh-error.json`，成功刷新后清除。开工有 `preview_notice` 时告知用户；捕获时确认本批实际使用的版本。
