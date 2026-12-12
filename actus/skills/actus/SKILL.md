---
name: actus
description: 通过 Actus 引擎发现并执行"动作"（.actus.md/.actus.schema.md）。当需要运行本机已资产化的工具（git 操作、跳板机拉取、云端 API、文件处理、SQL 等）或想知道有哪些可复用动作时使用。优先用 MCP 工具（actus_*），无 MCP 时用 actus CLI 等价命令。
---

# Actus 动作引擎（宿主无关通用技能）

Actus = 动作库 + 执行引擎。**动作写一次，所有 AI 宿主通过 MCP 或 CLI 复用**。
本技能不绑定任何客户端；只描述「发现 → 检查 → 执行 → 读结果」四步。

## 0. 接入方式（二选一）

**A. MCP（推荐）**：宿主已挂 `actus` MCP server 时，工具列表里会有：
- 管理面：`actus_list` / `actus_info` / `actus_status` / `actus_preview`
- 动作面：每个动作一个工具（`actus.basics.calculator` → `actus_basics_calculator`）

挂载见 `actus/docs/MCP_MOUNT.md`（`actus config <client>` 生成配置）。

**B. CLI**：`actus <command>`（与 MCP 工具一一对应）：

| 目的 | CLI | MCP |
|---|---|---|
| 列动作 | `actus list` | `actus_list` |
| 看动作详情/参数 schema | `actus info <id>` | `actus_info` |
| 预演（打印将执行的入口与参数） | `actus preview <id> '{...}'` | `actus_preview` |
| 执行 | `actus run <id> '{...}'` | 动作同名工具 |
| 查长任务 | `actus status <exec_id>` | `actus_status` |

所有命令支持 `--json` 结构化输出；错误体统一 `{status, error:{code, message, details}}`。

## 1. 发现动作

先 `actus list`（或 `actus_list`），按 `id` / `tags` / `kind` 筛选。
- `kind: exec` 可执行；`kind: demo` 是演示资产（不可执行，会返回
  `demo_not_executable`，请运行其 `demo:` 指向的主动作）；
- `kind: bundle` 展开成员；`doc` 类同样不可执行。

## 2. 检查再执行（纪律）

1. `actus info <id>` 看 **args schema**（必填参数、类型、默认值）与 `permissions`；
2. 参数不确定时先空跑 `actus preview`——它不产生副作用，只显示将执行的形态；
3. 需要确认的动作（`trust=audit` 且含写操作）会走确认通道；`--yes` 仅在你
   已经人工确认后使用。

## 3. 读结果

统一回执：`status ∈ ok|failed|running`，`data` 为动作返回体（Ω-gate 契约：
内层 `data.status==ok` 才算成功）。

| 错误码 | 含义 / 处置 |
|---|---|
| `action_not_found` | id 不存在（先 `list`，注意 demo 后缀） |
| `param_invalid` / `missing_param` | 参数缺/类型错，看 `details` |
| `trust_rejected` | 当前信任级别不允许执行，需显式提权或审批 |
| `permission_denied` / `visibility_denied` | 权限/可见性门禁 |
| `auth_required` | gated 动作需密钥（Vault 注入） |
| `dependency_missing` / `dependency_cycle` | 依赖链问题 |
| `block_failed` | 动作代码自身失败（非引擎错误，看 `data.error`） |
| `entry_no_output` | 入口块无输出，按契约不记 ok |
| `demo_not_executable` | 跑的是演示资产，改跑主动作 |
| `internal` | 引擎自身异常（附 traceback 细节） |

## 4. 打包与分发（团队复用）

```
actus pack <dir> [--output x.actuspack]        # 打包（含 manifest 与 git 来源追溯）
actus inspect <pack 或 dir> [--json]           # 体检：trust/权限/凭据声明/languages/完整性
actus install --pack <x.actuspack>             # 装包（先体检后安装，门禁前置）
actus uninstall --name <name>                  # 回收（pack 装的用 --name）
```

`inspect` 只报 secrets 的 **env 名**，绝不含凭据值；篡改包被 md5 对账拦截。

## 5. 常见坑

- **Windows 管道编码**：宿主 spawn 子进程时设 `PYTHONUTF8=1` 与
  `PYTHONIOENCODING=utf-8`，否则中文回执可能乱码；
- **`ACTUS_REPO_ROOT` 未设** → 只看到包内种子动作，看不到自己的动作仓；
- **长任务**：MCP 侧 >2s 自动转后台并返回 `task_id`，用 `actus_status` 轮询；
  CLI 侧直接阻塞等待（可 `--timeout` 控制）；
- **不要自己猜测试参数**：`info` 里的 `args` 才是唯一真源。