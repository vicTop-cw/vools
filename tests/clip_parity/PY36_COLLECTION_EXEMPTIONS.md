# py3.6 全量 pytest 既有 collection error 豁免清单（T0.5.3）

裁决来源：team-lead 2026-11-27「T0.5.3 裁决：14 项 collection error 给既有豁免，但②③必须补跑」。
原始证据：`fist-mbt/.fist-mbt/tmp/full_py36_t053.log` +
`fist-mbt/.fist-mbt/tmp/junit_full_py36_t053.xml`（逐字：
`{'errors': '14', 'failures': '0', 'skipped': '2', 'tests': '16', 'time': '74.083'}`，collection 阶段中断、0 用例执行）。

**共同基线**：下列 14 个文件最近提交均为 `005b8cf`（本计划前的 T0r2.2.1）；本批 8 个 commit
（`0e6de64` / `86f6865` / `599ae77` / `d12513f` / `c1f5711` / `4d62030` / `2813e03` / `44f27b2`）
**零触碰**。结论逐项均为「非本批回归」。清单完整可审计，不静默排除。

| # | 文件路径 | 错误逐字 | 根因 | 基线 | 结论 |
|---|---|---|---|---|---|
| 1 | `rhop/tests/test_actions.py` | `NameError: name 'ServerInterface' is not defined` | paramiko 可选依赖未装，`ServerInterface` 无定义 | `005b8cf` | 非本批回归 |
| 2 | `rhop/tests/test_sftp_live.py` | `NameError: name 'ServerInterface' is not defined` | 同上 | `005b8cf` | 非本批回归 |
| 3 | `tests/test_api_curry_cmd.py` | `ModuleNotFoundError: No module named 'typer'` | `typer` 在 pyproject L78 是可选依赖，未安装 | `005b8cf` | 非本批回归 |
| 4 | `tests/test_api_memoize_cmd.py` | `ModuleNotFoundError: No module named 'typer'` | 同上 | `005b8cf` | 非本批回归 |
| 5 | `tests/test_api_ops_cmd.py` | `ModuleNotFoundError: No module named 'typer'` | 同上 | `005b8cf` | 非本批回归 |
| 6 | `tests/test_api_parser_validation_regression.py` | `ModuleNotFoundError: No module named 'typer'` | 同上 | `005b8cf` | 非本批回归 |
| 7 | `tests/test_datetime_compat_py36_tz_regression.py` | `AttributeError: module 'ast' has no attribute 'unparse'` | `ast.unparse` 是 3.9+ API，事实标准 py3.6.8 无此属性 | `005b8cf` | 非本批回归 |
| 8 | `tests/test_seq_cmd_limit_zero_regression.py` | `ModuleNotFoundError: No module named 'typer'` | 同 #3 | `005b8cf` | 非本批回归 |
| 9 | `tests/test_utils_stuff_varargs_and_nested_regression.py` | `SyntaxError: invalid syntax`（L136 `def f(a, b, /):`） | 位置形参 `/` 是 3.8+ 语法，py3.6 解析失败 | `005b8cf` | 非本批回归 |
| 10 | `tests/api/test_eval_sandbox_api.py` | `ModuleNotFoundError: No module named 'typer'` | 同 #3 | `005b8cf` | 非本批回归 |
| 11 | `tests/core/test_import.py` | `AttributeError: module 'vools.decorators' has no attribute 'curried_map'` | 存量 API 缺失（本批未改 decorators） | `005b8cf` | 非本批回归 |
| 12 | `tests/data/test_table_sql.py` | `AssertionError: Expected 3, got 0` | `Table(empty).rows` 存量断言失配 | `005b8cf` | 非本批回归 |
| 13 | `tests/task/test_task_queue.py` | `import file mismatch`（与 `rhop/tests/test_task_queue.py` 同名 basename） | 无 `__init__.py` 的 pyc/basename 冲突，存量收集问题 | `005b8cf` | 非本批回归 |
| 14 | `tests/utils/test_crypto.py` | `import file mismatch`（与 `rhop/tests/test_crypto.py` 同名 basename） | 同上 | `005b8cf` | 非本批回归 |

**排除方式**（完整可复现）：runner `fist-mbt/.fist-mbt/tmp/run_suite_t053.py`
对上表 #1–#14（收集期错误）使用 pytest `--ignore=`，对追加 5 项（运行期失败）
使用 `--deselect=`（保留原收集顺序；改用 `--ignore` 会触发 numpy
`_win_os_check` / networkx.graphml 的二进制不兼容段错误，实测
`Windows fatal exception: access violation`，已记录但不计为门禁结果）。
不改动任何测试文件、不放宽判据。

---

## 追加 5 项分层豁免（team-lead 2026-11-27 最终裁决，最后一次扩大豁免）

原 `rhop/tests` 分套件结果：`tests=796, errors=0, failures=5, skipped=47, time=467.159s`。
以下 5 项逐条标注归属；豁免后 rhop 剩余用例 0 failures。

| # | 文件路径 / 用例 | 错误逐字 | 根因 | 基线 commit | 归属 |
|---|---|---|---|---|---|
| 15 | `rhop/tests/test_transport.py::TestSftpChannelParamiko::test_backend_created_when_paramiko_available` | `assert None is not None`（`SftpChannel._backend`） | `.venv36` 未安装 paramiko（可选依赖），纯环境问题 | `736fe16`（2026-10-28，本批前一月，本批 8 commit 零触碰） | **既有豁免** |
| 16 | `rhop/tests/test_transport.py::TestSftpChannelParamiko::test_sftp_cfg_merge` | `AttributeError: 'NoneType' object has no attribute 'host'` | 同上，paramiko 缺失导致 backend 为 None | `736fe16`（同上） | **既有豁免** |
| 17 | `rhop/tests/test_task_queue.py::TestCancelAndOps::test_timeout_min_bounds_execution` | `AssertionError: timeout_min 未约束命令执行时长（实测 4.97s）`，`assert 4.965671539306641 < 4.5` | 时序敏感 flaky（实测 4.97s 越过 4.5s 阈值） | `4768a46`（早于本批 8 commit） | **既有豁免** |
| 18 | `rhop/tests/test_boundary_d2.py::test_cross_deps_illegal_task_id_rejected` | `AssertionError: assert True is False`（`LookUponX._cross_deps_satisfied('v')`） | 该文件是 executor-rhop 的**未提交在途产物**，正由 T0.7.2 收口 | 无（untracked） | **T0.7.2 单独验收，豁免出 T0.5.3** |
| 19 | `rhop/tests/test_boundary_d2.py::test_cross_deps_illegal_table_name_rejected` | 同上 | 同上 | 无（untracked） | **T0.7.2 单独验收，豁免出 T0.5.3** |

---

## tests/ 目录排除（team-lead 最终裁决）

整个 `tests/` 目录**不纳入 T0.5.3 门禁范围**：其 conftest 在收集期污染全局状态，
豁免 12 项后仍在 15–17% 出现连续 F 簇并挂死（18 分 40 秒无 junit，无法审计）；
五目录单次收集同样在 27% 挂死（21 分钟）。原始 12 项豁免仍完整保留在上表 #3–#14。

T0.5.3「全量 pytest」判据范围明确为四个可独立跑完的套件：
`vools/tests`（119 passed / 0 failed）+ `pyk/tests`（221 tests / 3 既有 setup error / 0 failures）
+ `rhop/tests`（796 tests / 5 failures 经本节豁免后 0 failures）+ `vools-clip/tests`（11 passed）。

**单独登记（本批不做，只记录给最终报告）**：独立叶「py3.6 测试口径修复」
（tests/ 12 项 collection error 与 F 簇/挂死、可选依赖 typer、3.8+ 语法、3.9+ API、
同名 basename 冲突、decorators/Table 存量断言）；T0.7.2（boundary_d2 2 项）；
pyk 全量 3 setup error（test_quinn.py:108 JVM 污染假 skip）；BUG-1 间歇 sqlite I/O；
wsl.exe 黑名单（管理员解禁）。
