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

**排除方式**（完整可复现）：`tests/clip_parity/` 之外的 runner
`fist-mbt/.fist-mbt/tmp/run_full_t053.py` 对以上 14 条逐项使用 pytest `--ignore=`，
其余目录（`vools/tests` / `pyk/tests` / `rhop/tests` / `vools-clip/tests` / `tests`）
全量收集并执行，不改动任何测试文件、不放宽判据。

**单独登记（本批不做，只记录给最终报告）**：独立叶「py3.6 测试口径修复」
（可选依赖 typer/paramiko、3.8+ 语法、3.9+ API、同名 basename 冲突、
decorators/Table 存量断言）。
