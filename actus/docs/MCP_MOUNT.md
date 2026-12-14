# Actus MCP 挂载指南（任何 AI 宿主 = 通用技能 + MCP）

> 2026-12-12 落地。目标定位：**动作只在 actus 里写一次，所有 AI 宿主
> （Loomy / workbuddy / Trae / Hermes / Claude / Cursor …）通过 MCP 统一接入**，
> 不再为每个宿主各写一份技能。

## 一、两步挂载

### 第 1 步：生成配置

```bash
actus config <client>            # client ∈ claude|cursor|cline|vscode|loomy|workbuddy|trae|hermes|generic
actus config generic --repo-root D:/path/to/your/Actus   # 指定动作仓（缺省自动探测 ../Actus）
```

输出一段 `mcpServers` JSON，关键字段的含义：

| 字段 | 含义 |
|---|---|
| `command` | 当前解释器绝对路径（`sys.executable`） |
| `args` | `["-m", "vools.actus.cli", "mcp"]` —— **stdio 传输** |
| `env.PYTHONPATH` | `<vools 仓根>;<vools 仓根>/actus` —— `vools` 主包与 `vools.actus` 命名空间扩展都要在路径上 |
| `env.ACTUS_REPO_ROOT` | 动作仓根（`<root>/actions/` 被扫描）；不设则只看包内种子动作 |
| `env.PYTHONUTF8` | `1` —— Windows 控制台/管道 UTF-8 保险 |

### 第 2 步：粘进宿主

各宿主配置位置见命令输出的提示行（按宿主版本核对菜单名）。核心原则：
**JSON 形态都同构于 `{"mcpServers": {name: {command, args, env}}}`**，只差外壳路径。

## 二、挂载后自检（三步）

1. 宿主工具列表出现 `actus_*`（动作即工具，命名规则 `_tool_name(action_id)`）；
2. 管理面工具可用：`actus_list` / `actus_info` / `actus_status` / `actus_preview`；
3. 实跑一个动作（推荐零参靶子 `actus_wordcount`）。

无宿主时的等价验证（同 env 直接起 server，JSON-RPC 握手）：

```bash
PYTHONPATH="<vools>;<vools>/actus" ACTUS_REPO_ROOT="<你的 Actus>" \
  python -m vools.actus.cli mcp
# stdin 逐行写：initialize → notifications/initialized → tools/list → tools/call
```

2026-12-12 实测（本机）：`initialize` 返回 `actus-mcp 0.1.0`，`tools/list`
**195 个工具**；`tools/call actus_wordcount` 返回 `status=running` + task_id，
`actus_status(task_id)` 轮询到 `status=ok`（长任务超 2s 自动转后台，不阻塞会话）。

## 三、设计要点（为什么不需要每宿主一份技能）

- **动作即工具**：`mcp_server.py` 扫 `ACTUS_REPO_ROOT/actions/**`，把每个动作
  动态映射为 MCP 工具（TTL 缓存），动作新增/修改无需改宿主侧任何配置；
- **治理在服务端**：信任级别 / 权限 / 凭据（Vault）/ 审计 / 沙箱 / Ω-gate
  全部由引擎裁决，宿主侧只负责把工具暴露给模型；
- **技能层退化为薄说明**：`skills/actus/SKILL.md` 只教「怎么发现动作、怎么调、
  怎么读错误码」，与任何宿主无关。

## 四、已知边界

- `actus config` 输出的 `PYTHONPATH` 绑定**当前解释器所在仓**；宿主机器若用
  另一套 Python，需把两处路径改到该机上的 vools/actus 检出位置；
- Hermes 在 WSL 内运行时 Windows 路径需 `/mnt/e/...` 映射；
- **SSE 传输（已验收，0.11.1）**：`actus mcp --transport sse --port 8765`，
  浏览器/远程客户端走 HTTP 长连接，适合多客户端共享一个 server。
  协议流（MCP SSE）：`GET /sse` → 首帧 `event: endpoint` + `data: /message?session_id=<id>`；
  之后 `POST /message?session_id=<id>` 发 JSON-RPC，响应从该会话的 SSE 流回来。
  **每个连接独立会话**（writer + MCPServer），互不串话；无会话 POST 返回 409。
  实测：双客户端各 195 工具、`tools/call` 长任务转后台后 `actus_status` 轮询 ok。