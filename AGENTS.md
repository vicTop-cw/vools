# AGENTS.md — vools

Python 项目（`pyproject.toml`）。开发任务以仓库内既有文档与测试为准。

## 线上仓库凭据（必读）

- 一切线上仓库操作（git push / release / PR / 包发布）一律使用环境变量认证：`GITCODE_TOKEN`、`GITHUB_TOKEN`、`PYPI_TOKEN`。
- 禁止交互式向用户索要账号密码，禁止弹窗要求凭据；缺少对应变量时直接报告，并先完成本地可进行的工作。
- 用法示例：
  - GitHub push：`git push https://x-access-token:${GITHUB_TOKEN}@github.com/<owner>/<repo>.git <branch>`
  - GitCode push：`git push https://oauth2:${GITCODE_TOKEN}@gitcode.com/<owner>/<repo>.git <branch>`
  - PyPI 发布：`python -m twine upload -u __token__ -p "$PYPI_TOKEN" dist/*`

## 本机文件搜索（先查索引，别全盘遍历）

本机常驻 `mcp-watcher` 文件索引守护（登录自启、实时增量同步），`E:\IDEProjects\AI` 与 `D:\work\clip` 已建库。找文件不要用 `Get-ChildItem -Recurse` / `find` / `grep -r`，先跑：

```powershell
& 'E:\IDEProjects\AI\_build\native\debug\build\cmd\main\main.exe' search 'E:\IDEProjects\AI' --keyword '<关键词>'
```

可追加 `--ext mbt`、`--type file|dir`、`--limit n`、`--format jsonl`；参数详解与守护管理见 `E:\IDEProjects\AI\mcp-watcher\AGENTS.md`。
