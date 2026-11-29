# 官方更新日志

## 入口

网页（SPA，需浏览器渲染）：

```text
https://www.markji.com/setting/logs
```

实际数据接口（公开，无需登录）：

```text
https://www.markji.com/api/v1/system/update_logs
```

返回：

```json
{"success": true, "data": {"value": "# 2026.11\\n..."}}
```

`data.value` 是 Markdown 全文。

抓取：

```bash
python -B scripts/fetch_markji_update_logs.py --out references/official-update-logs.md
python -B scripts/fetch_markji_update_logs.py --head 40
```

## 2026.11 关键条目

```text
## 电脑网页端更新
- 支持挖空内文本添加样式（App 需更新至 5.25.00 及以上）

## iOS 5.25.00
- 适配挖空内添加文本样式

## 安卓 5.25.00
- 适配挖空内添加文本样式
```

这解释了 2026-11-28 的实卡验证：`[F#1#[T#B,!d16056#优点]：…]` 可用，但旧版 tutuji FAQ 仍写“普通挖空里套样式是错的”。

## 使用规则

- 官方更新日志是**官方来源**，优先级高于 tutuji 社区 FAQ；
- 但更新日志可能只写“网页端支持”，App 需要最低版本；写卡前确认目标客户端版本；
- 读到新能力后仍建议最小样卡写入+客户端展开确认；
- 引用时记录读取日期和条目，例如：

```text
docs: markji-update@2026.11, client@5.25.00
```
