# 网页新建空牌组与改名

用 `scripts/web_deck.py` 操作 Markji 官网界面。需要本机 Python、Playwright 和 Chrome，不需要 Agent 的浏览器技能、不调用 OpenAPI，也不读取 Cookie、密码或 API Key。只处理名称，不导入卡片、不发布、不移动、不删除。

以下命令相对于 MC4 目录执行。默认复用内置 TXT 模块的独立 Chrome 配置，不需安装其他技能。需要切换账户时，在子命令前加 `--profile <独立配置目录>`，不要用日用 Chrome 配置。首次由用户用 `login` 在可见浏览器中登录并确认账号，之后可后台运行。仅在明确要求建空牌组或改名时使用；导入已有批次按 [TXT 交付](txt-workflow.md) 和 G4 执行，不能在预检时另行建组。

```powershell
python -B scripts/web_deck.py login
python -B scripts/web_deck.py create --name "新牌组"
python -B scripts/web_deck.py rename --url "https://www.markji.com/deck/editor/<实际ID>" --expect-name "原名称" --name "新名称"
```

- 默认预检不填写标题。只有用户授权当前账户、具体操作和名称后，才在命令末尾追加 `--commit`。
- 新建直达 `/deck/editor/new`，在「未命名牌组」标题框填写并按回车才提交。新建前按当前牌库视图查重，不保证全账户跨文件夹查重；若目标要求指定文件夹，先向用户说明本命令不支持指定文件夹。
- 改名必须用具体编辑链接和旧名称双重匹配；不按名字猜牌组，不接受 `/new`。已是请求名称且与预期一致时不写。
- `verified` 表示已通过独立导航回读新标题；新建还要求在重新加载的牌库视图出现唯一匹配，并返回具体编辑链接。`preview`／`unchanged` 没有写入。退出码 3 / `uncertain` 表示已动标题、但回读未完成，先只读查牌库和目标，不自动重试。退出码 1 / `no_write` 表示未动标题；如登录确认超时，先在同一配置中手动登录。
