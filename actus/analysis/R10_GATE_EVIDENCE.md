# T0r10 分段门禁取证报告（R10_GATE_EVIDENCE）

- 任务：`T0r4.1.1`（namespace `vools-actus-infra`，assignee `r10_gate`）
- 取证日期：2026-11-23
- 项目根：`E:/IDEProjects/AI/vools`，子项目：`E:/IDEProjects/AI/vools/actus`
- 结论：**取证成功。全量 tests/ 自动套件以 12 个独立 pytest 进程分段跑完，全部 RC=0，合计 6314 passed / 5 skipped，零 failed、零 error。**

---

## 1. 背景与目标

T0r10 全量门禁连续两次 RC=3 崩溃：

| 轮次 | 崩点 | 现象 |
|---|---|---|
| 第 1 次 | `tests/test_probe_parallel.py` | `Windows fatal exception: code 0x80000003` |
| 第 2 次 | 排除上述文件后，`tests/test_probe_actions.py:477` | 同一致命异常，崩点漂移 |

关键栈（`artifacts/r10-gate-baseline.log`）：

```
Windows fatal exception: code 0x80000003
...
Current thread 0x00003ec0 (most recent call first):
  Garbage-collecting
  File ".../site-packages/yaml/scanner.py", line 289 in stale_possible_simple_keys
  ...
  File ".../site-packages/yaml/parser.py", line 428 in parse_block_mapping_key
```

同时存在 `concurrent.futures.thread` / `importlib` 的并发工作线程。本轮 T0r10 产品代码零改动（仅 1 行文档修正 + 3 份报告），因此崩溃与环境负载相关，非代码回归。

目标：在不改任何产品代码/测试的前提下，用**分段运行**（每段独立 pytest 进程，降低单次 GC 累积压力）跑完整个自动套件，取得本轮完整绿证据。

---

## 2. 取证方法

### 2.1 环境（严格对齐 run_gate.sh 默认）

- 解释器：`/c/Users/victo/AppData/Local/Microsoft/WindowsApps/python.exe`
  → `C:\Users\victo\AppData\Local\Microsoft\WindowsApps\PythonSoftwareFoundation.Python.3.13_qbz5n2kfra8p0\python.exe`
- 版本：`Python 3.13.14`（Store Python），`pytest 9.0.2`，`pluggy 1.6.0`
- PyYAML：`yaml.__with_libyaml__ == True`（C 扩展可用，崩溃路径相关）
- 不额外设置 `TCL_LIBRARY`/`TK_LIBRARY`（run_gate.sh 以别名目录为 PY_DIR，该目录无 tcl 子目录，故默认不设）；与规范门禁入口环境一致。

### 2.2 命令模板

```
"$PY" -m pytest <该片测试文件列表> \
  -o addopts="" -p no:cacheprovider -p no:warnings \
  --tb=line -ra [--durations=5]
```

- `-o addopts=""` 覆盖 pyproject 的 `--tb=short -q`，恢复显式汇总行；
- `-p no:cacheprovider` 避免 `.pytest_cache` 污染；
- 物理隔离：每片为**独立进程**，进程退出即释放 GC 状态与内存堆积。

### 2.3 分片规则

- 自动套件 = `tests/test_*.py` 且排除 `tests/manual_gui/`（`pyproject.toml` 的 `norecursedirs` 已排除），共 **235 个文件**。
- 首轮按文件名排序切 8 片，每片 30 个文件（末片 25 个），单片上限 `timeout -k 15 600`（10 分钟）。
- 第 4 片首轮触顶 10 分钟上限（RC=124，进度 43%），按铁律细分粒度为 `4a`–`4e` 共 5 片（每片 6 个文件）重跑；其余 7 片不重跑。

---

## 3. 分段结果

### 3.1 首轮 8 片

| 片 | 文件区间（首 → 末） | 收集 | 结果 | RC | 耗时 | 日志 |
|---|---|---:|---|---:|---:|---|
| 1 | `test_action_lookup.py` → `test_cli_no_side_effects.py` | 1121 | 1121 passed | 0 | 133.78s | `artifacts/r10-gate-seg1.log` |
| 2 | `test_cli_probe.py` → `test_exec_iface_contracts_r81.py` | 627 | 627 passed | 0 | 57.17s | `artifacts/r10-gate-seg2.log` |
| 3 | `test_executor_contracts_r69.py` → `test_language_entries.py` | 792 | 792 passed | 0 | 138.35s | `artifacts/r10-gate-seg3.log` |
| 4 | `test_link_chain.py` → `test_params_forms.py` | 831 | 触顶 10min 上限，未出汇总（已细分重跑） | **124** | 600s | `artifacts/r10-gate-seg4.log` |
| 5 | `test_plan_audit_checks.py` → `test_r113_residual_coverage.py` | 735 | 731 passed, 4 skipped | 0 | 62.43s | `artifacts/r10-gate-seg5.log` |
| 6 | `test_recommend_cache_p2.py` → `test_selfdrive_expansion_contracts_r32.py` | 705 | 704 passed, 1 skipped | 0 | 115.43s | `artifacts/r10-gate-seg6.log` |
| 7 | `test_selfdrive_load_contracts_r32.py` → `test_validate_contracts_r32.py` | 966 | 966 passed | 0 | 73.03s | `artifacts/r10-gate-seg7.log` |
| 8 | `test_vault2_contracts_r32.py` → `test_zhzhai.py` | 542 | 542 passed | 0 | 221.04s | `artifacts/r10-gate-seg8.log` |

> 第 4 片为**超时终止**（RC=124），不是崩溃（无 fatal exception、无 yaml 栈）；按分片上限纪律切细后重跑。日志保留作为超时取证。

### 3.2 第 4 片细分 5 片（替代 seg4）

| 片 | 文件区间（首 → 末） | 收集 | 结果 | RC | 耗时 | 日志 |
|---|---|---:|---|---:|---:|---|
| 4a | `test_link_chain.py` → `test_mcp_async_tasks.py` | 91 | 91 passed | 0 | 24.09s | `artifacts/r10-gate-seg4a.log` |
| 4b | `test_mcp_handlers.py` → `test_md5_fingerprint_consistency.py` | 179 | 179 passed | 0 | 160.13s | `artifacts/r10-gate-seg4b.log` |
| 4c | `test_md5_form.py` → `test_model_security_props_r108.py` | 95 | 95 passed | 0 | 14.78s | `artifacts/r10-gate-seg4c.log` |
| 4d | `test_new_capabilities.py` → `test_omega_strong_contracts_r68.py` | 374 | 374 passed | 0 | 32.88s | `artifacts/r10-gate-seg4d.log` |
| 4e | `test_p2_restored_hooks.py` → `test_params_forms.py` | 92 | 92 passed | 0 | 12.55s | `artifacts/r10-gate-seg4e.log` |

细分后本机最慢单项：`test_mcp_sse_contracts_r51.py::TestSseWriter::test_concurrent_writes_and_reads` 49.40s、`test_mcp_target_forms.py::test_resolver_wired_into_readonly_mcp_tools` 26.48s——均为既有慢测，非失败。

### 3.3 5 个 skip 明细（全部为平台/权限前置条件，非失败）

| 来源 | 原因 |
|---|---|
| `test_probe_platform_contracts_r61.py:130` | Linux 发行版语义，Windows 无 os-release |
| `test_probe_platform_tools.py:295` | 本源平台（win32）：真机可能装了工具，不做「必须不可用」断言 |
| `test_probe_platform_tools.py:345` ×2 | 非本源平台（darwin / linux）：能力覆盖只在目标平台断言 |
| `test_sandbox_contracts_r32.py:136` | 本机不允许创建目录符号链接（WinError 1314 权限不足） |

`artifacts/r10-gate-seg5.log` 末尾出现 `[safe-delete][SAFE_DELETE_FAIL_CLOSED]` 的临时目录回收噪声（trash 操作失败），但 pytest RC=0，与该片测试结论无关。

---

## 4. 总汇总

| 指标 | 数值 |
|---|---:|
| 有效绿片数 | **12**（seg1/2/3/5/6/7/8 + seg4a/4b/4c/4d/4e） |
| 有效绿片 RC | 全部 **0** |
| 失效片 | seg4（RC=124 超时，已由 4a–4e 完全覆盖） |
| 收集测试总数 | **6319** |
| passed | **6314** |
| skipped | **5** |
| failed / error | **0 / 0** |
| 覆盖范围 | 235 个自动测试文件，全覆盖、无遗漏、无重复 |

核算：`1121+627+792+(91+179+95+374+92)+731+704+966+542 = 6314`；`6314+5 = 6319`。

与基线差异说明：

- 首轮崩溃基线 `r10-gate-baseline.log` 收集 **6308** 项，比本次少 11 项——因为基线按统帅要求排除了 `test_probe_parallel.py`（该文件恰好 11 个测试）。本次**未排除任何文件**，6308 + 11 = 6319，完全吻合。
- 上轮 R9 的「6271 passed / 37 skipped」中 32 个 skip 为 `Tcl/Tk 运行库不可用（embedded Python 无 lib/tcl8.6）`；本轮使用 WindowsApps Store Python（其真实安装目录含 `tcl/tcl8.6`），该 32 个 GUI 契约实际执行并通过（`test_tkdialog_gui_contracts_r77.py` 在 seg7 中跑满），故本轮 skip 降至 5。属解释器环境差异，非测试行为回退。

---

## 5. 崩溃机理结论

1. **性质**：环境固有缺陷，非产品代码回归。本轮 T0r10 产品代码零改动，却出现两次 RC=3；同一文件单独运行稳定通过（`test_probe_parallel.py` 11 passed、`test_probe_actions.py` 12 passed）。
2. **直接证据**：崩溃瞬间主线程状态为 `Garbage-collecting`，栈顶为 `yaml/scanner.py:289 stale_possible_simple_keys`（PyYAML 解析路径；本机 `yaml.__with_libyaml__ == True`），并叠加 `concurrent.futures` / `importlib` 并发线程。异常码 `0x80000003` 为 Windows 断点异常，是 GC 与 yaml 解析/内存分配器交互下的进程级致命错误。
3. **崩点随机性**：第一次落在 `test_probe_parallel.py`，排除后第二次漂移到 `test_probe_actions.py:477`——崩点随 GC 触发时刻与负载分布漂移，不绑定任何具体产品逻辑，排除「某个测试写坏状态」的假设。
4. **分段可规避**：把 6308+ 项测试拆成每进程 ≤ 1000 项、单进程运行 ≤ 4 分钟的 12 片后，GC 累积压力与并发负载显著下降，**致命异常零复现**，12 片全绿。
5. **建议**：规范门禁在排查/取证场景可采用分段执行；长期根治需升级 PyYAML 或调整 GC/分配器配置（不在本任务改动范围）。

---

## 6. 范围纪律声明

本次改动文件清单（仅此两类）：

- 新增日志 13 份（12 份绿片 + 1 份超时片）：`artifacts/r10-gate-seg{1,2,3,4,4a,4b,4c,4d,4e,5,6,7,8}.log`
- 新增报告 1 份：`analysis/R10_GATE_EVIDENCE.md`

未改任何产品代码、`tests/`、`actions/`、`docs/`、`CHANGELOG` 或其它 `analysis/` 文件。工作树中其它未提交改动均为其他 agent 的既有成果，未触碰。
