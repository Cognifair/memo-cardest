# 可选支链清单

本技能的核心功能独立可用；下列能力仅按任务需要调用。

**由 `memo-series.json` 生成，请勿手改**：新增技能只改清单，再跑 `sync-series`。

**分发渠道是 GitHub 公开仓库**：`repository_url` 即安装来源；`marketplace_listing` 恒为 `null`。

**安装必须是 git 工作副本**：复制文件或解压 ZIP 装出来的目录没有 `.git`，同步会返回 `skipped: not_a_git_checkout`。

```json
{
  "schema": 1,
  "skill_id": "memo-cardest",
  "auto_check": false,
  "throttle_hours": 24,
  "allowed_version_hosts": [
    "raw.githubusercontent.com"
  ],
  "new_skill_discovery": {
    "provider": "github_public",
    "owner": "Cognifair",
    "repo_prefix": "memo-",
    "auto_check": false,
    "max_pages": 3,
    "max_candidates": 10
  },
  "satellites": [
    {
      "id": "memo-mineruocr",
      "name": "Memo-MinerUOCR",
      "capability": "扫描件与大 PDF 识别、拆分并合并 Markdown",
      "install_source": "github_public_repository",
      "repository_url": "https://github.com/Cognifair/memo-mineruocr",
      "repository_branch": "main",
      "marketplace_listing": null,
      "version_url": "https://raw.githubusercontent.com/Cognifair/memo-mineruocr/main/version.json"
    },
    {
      "id": "memo-canvas",
      "name": "墨兰迪 Memo-Canvas",
      "capability": "表格图片与 LaTeX array 表格制作，扫描图像高清化与忠实重绘",
      "install_source": "github_public_repository",
      "repository_url": "https://github.com/Cognifair/memo-canvas",
      "repository_branch": "main",
      "marketplace_listing": null,
      "version_url": "https://raw.githubusercontent.com/Cognifair/memo-canvas/main/version.json"
    },
    {
      "id": "memo-txt",
      "name": "墨记文档导入 Memo-TXT",
      "capability": "TXT 容器格式、分卡校验与图片回填",
      "install_source": "github_public_repository",
      "repository_url": "https://github.com/Cognifair/memo-txt",
      "repository_branch": "main",
      "marketplace_listing": null,
      "version_url": "https://raw.githubusercontent.com/Cognifair/memo-txt/main/version.json"
    },
    {
      "id": "memo-ankigo",
      "name": "迁墨 Memo-AnkiGo",
      "capability": "Anki 图片挖空转墨墨原生遮罩",
      "install_source": "github_public_repository",
      "repository_url": "https://github.com/Cognifair/memo-ankigo",
      "repository_branch": "main",
      "marketplace_listing": null,
      "version_url": "https://raw.githubusercontent.com/Cognifair/memo-ankigo/main/version.json"
    },
    {
      "id": "memo-qahelper",
      "name": "Memo-QAhelper",
      "capability": "墨墨记忆卡使用答疑（官方百科与论坛）",
      "install_source": "github_public_repository",
      "repository_url": "https://github.com/Cognifair/memo-qahelper",
      "repository_branch": "main",
      "marketplace_listing": null,
      "version_url": "https://raw.githubusercontent.com/Cognifair/memo-qahelper/main/version.json"
    },
    {
      "id": "memo-cardlink",
      "name": "卡跳跳 Memo-CardLink",
      "capability": "卡片单向跳转、双向互链与 Card 引用审计（原 Memo-Link）",
      "install_source": "github_public_repository",
      "repository_url": "https://github.com/Cognifair/memo-cardlink",
      "repository_branch": "main",
      "marketplace_listing": null,
      "version_url": "https://raw.githubusercontent.com/Cognifair/memo-cardlink/main/version.json"
    }
  ],
  "series_self": {
    "id": "memo-cardest",
    "name": "墨卡大师 Memo-Cardest",
    "capability": "核心制卡：知识拆解、题型、正文语法与牌组操作",
    "install_source": "github_public_repository",
    "repository_url": "https://github.com/Cognifair/memo-cardest",
    "repository_branch": "main",
    "marketplace_listing": null,
    "version_url": "https://raw.githubusercontent.com/Cognifair/memo-cardest/main/version.json"
  }
}
```
