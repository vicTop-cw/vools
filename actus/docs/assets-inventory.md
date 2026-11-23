# 存量资产盘点（assets-inventory）

> 生成时间：2026-11-22
> 归属：vools actus 基建迭代 T0r9 · Lane A（fist 任务 T0r2.1.1，namespace `vools-actus-infra`）
> 依据：`vools/actus/future_plan.txt` §0 / §2 / §4 / §6（2026-10-19 修订版「本机存量资产迁移」主线）
> 数据源：本机只读扫描 `E:/IDEProjects/AI/`（含 `vools/actus/`、`Actus/` 原始仓），未修改任何被扫描文件。

## 盘点口径

- **已验证工具**：能同时指出「核心逻辑位置」+「既有测试路径」，且两者经文件存在性实核验。
- **证据强度**：
  - **A**：核心逻辑在独立可复用模块（`.py`）+ 对应测试文件均实存；
  - **B**：动作定义文件（`.actus.md`）实存 + 其声明的测试文件实存；
  - **C**：仅有声明或仅单一路径实存（本轮 0 项，**不计入出口数**）。
- 只登记有实证的资产；`future_plan §5`「不为凑动作数造动作」、`§6` 止损规则一并遵守。

## 迁移候选与已核实资产清单

| # | 资产名 | 核心逻辑位置 | 既有测试路径 | 薄封装可行性 | 证据来源 | 强度 |
|---|---|---|---|---|---|---|
| 1 | jump.push（跳板机推送，paramiko/SFTP） | `vools/actus/vools/actus/jump.py`（docstring 明示「供 .actus.md 动作和测试共用」）+ 动作 `Actus/actions/private/jump.actus/jump_push.actus.md` | `vools/actus/tests/test_jump_paramiko_guard.py`、`test_jump_shell_quote.py`、`test_jump_batch_guard.py`、`test_jump_contracts_r58.py`；`Actus/tests/test_jump.py`、`test_jump_paramiko.py` | **高**：核心已在 `jump.py` 独立模块，动作仅做 params→签名映射，无需重写 | jump.py docstring + cfg `"tests"` 声明 + 双仓测试文件实存 | A |
| 2 | jump.pull（跳板机拉取） | 动作 `Actus/actions/private/jump.actus/jump_pull.actus.md`（复用 `jump.py`） | `Actus/tests/test_jump_e2e.py`、`test_jump.py`、`test_jump_paramiko.py` | **高**：复用 `jump.py`，动作薄封装 | cfg `"tests"` 声明 + 测试文件实存 | B |
| 3 | jump.sync（双向增量同步） | 动作 `Actus/actions/private/jump.actus/jump_sync.actus.md`（复用 `jump.py`） | `Actus/tests/test_jump.py`、`test_jump_paramiko.py` | **高**：复用 `jump.py`，动作薄封装 | cfg `"tests"` 声明 + 测试文件实存 | B |
| 4 | jump.show（远端目录列举，纯 SFTP stat） | 动作 `Actus/actions/private/jump.actus/jump_show.actus.md`（复用 `jump.py`） | `Actus/tests/test_jump_paramiko.py` | **高**：复用 `jump.py`，动作薄封装 | cfg `"tests"` 声明 + 测试文件实存 | B |
| 5 | git.ops（仓库创建/PR/Issue/Release 协作） | 动作 `Actus/actions/system/git_ops.actus.md`（main 自包含：stdlib `urllib.request` + `subprocess`） | `Actus/tests/test_git_ops.py` | **中**：逻辑为自包含 stdlib main，可薄封装；建议先抽出可复用模块 | action main 实读 + 测试文件实存 | B |
| 6 | vault 核心（凭据加密存储/注入） | `vools/actus/vools/actus/vault.py` + `vault2.py`（docstring 明示 API 与模块职责） | `vools/actus/tests/test_vault_roundtrip.py`、`test_vault2_contracts_r75.py`、`test_vault_resolver_contracts_r92.py`、`test_kek_rotation_crash_matrix.py`；`Actus/tests/test_vault.py`、`test_vault2.py` | **高**：核心已独立模块化，动作直接 import | 模块 docstring + 双仓测试文件实存 | A |
| 7 | vault.auth（PIN+机器指纹校验） | 动作 `Actus/actions/vools/vault.auth.actus.md` → `from vools.actus.vault2 import Vault2`（L133） | `Actus/tests/test_vault_auth.py`、`test_mcp_vault_runtimes.py` | **高**：核心在 `vault2.py`，动作仅薄封装 | 动作源码 import 实读 + 测试文件实存 | A |
| 8 | vault.register（身份与机器注册） | 动作 `Actus/actions/vools/vault.register.actus.md` → `Vault2` | `Actus/tests/test_vault_register.py` | **高**：核心在 `vault2.py` | 动作源码 import 实读 + 测试文件实存 | A |
| 9 | vault.set / vault.get（凭证读写） | 动作 `Actus/actions/vools/vault.set.actus.md`、`vault.get.actus.md` → `Vault2` | `Actus/tests/test_vault_set.py`、`test_vault_get.py` | **高**：核心在 `vault2.py` | 动作源码 import 实读 + 测试文件实存 | A |
| 10 | env_config / sys.env（环境变量配置，默认 vault 加密） | 动作 `Actus/actions/system/env_config.actus.md`（配合 `vault.py` 的 `resolve_secrets`） | `Actus/tests/test_env_config.py` | **中**：future_plan §2 已标注「需先修自包含问题」，修复后可直接薄封装 | action 实读 + future_plan §2 + 测试文件实存 | B |
| 11 | git.note（仓库即云便签） | 动作 `Actus/actions/system/git_note.actus.md`（cfg `"tests": ["tests/test_git_ops.py"]`） | `Actus/tests/test_git_ops.py` | **中—高**：与 git.ops 同族，可与第 5 项一起抽公共模块 | cfg `"tests"` 声明 + 测试文件实存 | B |
| 12 | webhook_receive（HMAC-SHA256 签名校验的 Webhook 接收器） | `vools/actus/vools/actus/webhook.py` + 动作 `Actus/actions/system/webhook_receive.actus.md` | `vools/actus/tests/test_webhook_contracts_r32.py`；`Actus/tests/test_webhook.py` | **高**：核心模块 + 动作双实存 | 模块/动作实存 + 双仓测试文件实存 | A |
| 13 | dialog 家族（alert/confirm/input/text/wait/toast） | `vools/actus/vools/actus/tkdialog.py` + 动作 `Actus/actions/system/dialog_*.actus.md` | `vools/actus/tests/test_tkdialog_contracts.py`、`test_tkdialog_gui_contracts_r77.py`；`Actus/tests/test_dialog_family.py` | **高**：核心在 `tkdialog.py`，动作为参数薄封装 | 模块/动作实存 + 双仓测试文件实存 | A |
| 14 | repo 管理（`.actus` 开发仓判定/创建/注册表） | `vools/actus/vools/actus/repo.py`（docstring 明示双条件判定与 API） | `vools/actus/tests/test_repo_contracts_r64.py` | **高**：核心已独立模块化 | 模块 docstring + 本仓测试文件实存（兄弟仓 `Actus/tests/test_repo_contracts_r64.py` 实测不存，已移除；单仓测试路径仍满足证据强度 A） | A |
| 15 | clipboard 工具（文本/图像剪贴板读写） | `vools/actus/vools/actus/clipboard.py` + 动作 `Actus/actions/system/tool_clipboard.actus.md` | `vools/actus/tests/test_clipboard_integration.py`；`Actus/tests/test_trust_model.py` | **高**：核心在 `clipboard.py` | 模块/动作实存 + 双仓测试文件实存 | A |
| 16 | macro 键鼠录制/回放（vools SendInput 底座） | 动作 `Actus/actions/system/macro_record.actus.md`、`macro_playback.actus.md` | `Actus/tests/test_macro_vools.py` | **中**：核心依赖本机 vools SendInput 底座，动作薄封装可行但需保留外部底座 | cfg `"tests"` 声明 + 测试文件实存 | B |

## 证据缺口（如实记录，不登记、不计入出口数）

- **dll32 rc6plus 测试链**：`future_plan §2` 列为首批迁移候选，但本机扫描（`E:/IDEProjects/AI/` 全仓文件名 + 源码/文档字符串检索、`C:/Users/victo` 家目录检索）**未找到任何核心逻辑文件或对应测试文件**。按「只登记有实证资产」原则不登记；若后续补齐实证，再按本表格式追加。
- 其余 107 项历史快照（见 `Actus/docs/assets-inventory.md`，2026-11-03 版）中标注 `unverified` 的动作，本轮未逐项复验测试文件存在性，故**不纳入本表已验证口径**。这不是否定其价值，而是本轮以「文件实存」为唯一硬标准。

## 阶段 0 出口条件达成判定

| 判定项 | 依据 | 结果 |
|---|---|---|
| 出口条件原文 | `future_plan §4` 阶段 0：`docs/assets-inventory.md` 盘点 **≥ 10 项** | — |
| 本轮已核实项数 | 上表 16 项（证据强度 A=9、B=7、C=0） | 16 |
| 是否达出口 | 16 ≥ 10 | **达成** |
| 止损规则 §6 | 盘点后可动作化资产 < 8 项 → 停；本轮 16 ≥ 8 | 未触发 |

**结论：阶段 0「资产盘点 ≥ 10 项」出口条件已达成（16 项，全部有核心逻辑位置 + 既有测试路径实证）。**

## 范围纪律审计

- 本轮**仅新增本文件** `vools/actus/docs/assets-inventory.md`。
- 未改动任何产品代码（`vools/actus/vools/actus/*.py`）、测试、`CHANGELOG.md`、其它 docs、`Find_BUG/`。
- 未整仓格式化、未删除任何文件；对 `E:/IDEProjects/AI/` 其余目录仅做只读扫描。

*（内容由 AI 基于本机实证生成，仅供参考）*
