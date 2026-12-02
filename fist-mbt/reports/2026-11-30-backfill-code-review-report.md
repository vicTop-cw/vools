# backfill.py 代码审查报告（2026-11-30）

- 审查目标：`vools/sql/backfill.py`（G5 通用回溯执行器，未跟踪新文件）
- 审查人：Code Reviewer（火眼眼）
- 方法：静态审查 + 真实执行复现 + 全量回归门禁
- 结论：**发现 2 个 🔴 blocker（均为静默数据错误，已修复）；0 个 🟡 / 💭 阻断项**

---

## 1. 总体印象

模块整体设计清晰：`day_list` / `_run_seq` / `run_backfill` 职责分层合理；"运行期读 `_par._psycopg2` 而非 import 时拷贝"这一处（L149）专门照顾了测试 mock，是很好的可测试性设计；seq 与 parallel 双路径同构返回、Linkis 不用 `sys.exit` 而 `raise RuntimeError`，约定落实到位。问题集中在**逐日变量注入**这一条链路上，两处都会导致"以为跑了一整段日期、实际只跑一天或跑错"，属于生产上最难察觉的静默错误，优先级最高。

---

## 2. 发现与修复

### 🔴 Bug A：`loop_var` 省略时静默只跑一天

**文件/位置**：`run_backfill` 原 L114-118

**现象**：模板是普通单 `@loop`（未声明 `parallel_work_id`）时，调用 `run_backfill(tpl, from, to)` 不传 `loop_var`，结果只执行 1 组，SQL 里注入的是模板默认值（如 `placeholder`），而不是逐日日期。

**复现（修复前实测）**：
```
CASE G (loop_var=None, plain loop): items=1 captured=["select 'placeholder' as day"]
```

**根因**：原代码用 `job.parallel_loop()` 推断变量名，而该方法（parser.py L802）只返回**声明了 `parallel_work_id`** 的 `LoopNode`；普通 loop 返回 `None`，于是 `if loop_var:` 整段被跳过，逐日值根本没注入。与 docstring "None 时取最外层 @loop 的变量（单 loop 模板够用）"直接矛盾。

**修复**：
- 新增 `_find_loop(job, loop_var=None)`：直接遍历 `job.nodes` 取最外层 `LoopNode`（parser 禁止嵌套 loop，故 nodes 中的 loop 即最外层），按变量名精确匹配。
- `loop_var=None` → 取最外层 loop 的 `var`；无 loop → 明确 `raise RuntimeError`（不再静默空跑）。
- 显式传了不存在的 `loop_var` → 明确报错。

**修复后实测**：`items=4`，逐日 `20260101`~`20260104` 全部正确注入，无 `placeholder`。

---

### 🔴 Bug B：自定义 `@loop` 分隔符被忽略，整段日期串被当成单日

**文件/位置**：`run_backfill` 原 L118 `ctx.put(loop_var, ",".join(days))`

**现象**：模板声明 `@loop d(d, '|')` 时，逐日值用逗号拼成 `20260101,20260102,...`，而 `Job.iterate`（parser.py L624）按 `loop.sep`（即 `|`）切分——切不出，整个串被当作**一个** day 注入。

**复现（修复前实测）**：
```
CASE E (sep='|', loop_var=d): items=1 captured=["select '20260101,20260102,20260103,20260104' as day"]
```

**根因**：注入侧硬编码逗号，消费侧按模板声明的 `sep` 切分，两侧口径不一致。`@loop` 语法本身支持 `NAME(VAR[, 'sep'])`（`_LOOP` 正则 group(3)），分隔符可配置。

**修复**：注入时用 `lp.sep or ","` 拼接：`ctx.put(loop_var, (lp.sep or ",").join(days))`，与 `iterate()` 的 `str(raw).split(n.sep)` 严格对称。

**修复后实测**：`items=4`，四天分别正确切出。

---

## 3. 改动清单

| 文件 | 改动 |
|---|---|
| `vools/sql/backfill.py` | 新增 `_find_loop()`；重写 `run_backfill` 的 loop 推断与逐日注入（sep 对齐 + 缺 loop / 非法变量名明确报错）；更新模块 docstring（补"按声明分隔符拼串""不要求 parallel_work_id"） |
| `tests/sql/test_vsql_api_sync_g1_g7.py` | G5 新增 3 例回归：`test_infer_loop_var_without_loop_var_arg` / `test_custom_loop_sep` / `test_missing_loop_and_bad_var_raise` |

---

## 4. 门禁验证

| 项目 | 结果 |
|---|---|
| 单文件 `tests/sql/test_vsql_api_sync_g1_g7.py` | 21 passed（原 18 + 新增 3），0 failed |
| 全量 `tests/sql` + `vools/tests/sql` | **323 passed / 0 failed / 0 errors / 1 skipped**（JUnit XML 统计，exit=0） |
| 1 skipped 说明 | Clip 真源缺席用例，与封版报告 §6 记载一致，非本次引入 |
| 复现脚本 | Bug A / Bug B 修复前后对比均已实测（见 §2） |
| 工作区 | 测试副产物 `derby.log` 已清理；未触碰无关 untracked 资产 |
| git 状态 | 仅 `tests/sql/test_vsql_api_sync_g1_g7.py` 有 tracked 改动；`vools/sql/backfill.py` 为原有未跟踪文件（本次在其上修改） |

> 环境注：`python -m pytest` 使用 3.13（3.6 venv 的 pytest 受沙盒 `sitecustomize` shim 的 `unlink(missing_ok=)` 干扰，属环境问题，非代码问题）；变更仍保持 Python 3.6 语法兼容（未用 f-string / 海象 / dataclasses）。

---

## 5. 兼容性与不变量

- `run_backfill` 对外签名不变；显式传 `loop_var` 的既有调用（含 `test_seq_shard_by_env` 等）行为不变。
- 并行模式（有 psycopg2）与 seq 模式（无 psycopg2）共用同一段注入逻辑，均受益于修复。
- 原"传错变量名静默空跑"改为明确报错——这是有意的正确性收紧：回溯跑错日期比报错危害更大。

---

## 6. 下一步建议

1. 建议将 `vools/sql/backfill.py` 纳入版本跟踪（当前为 untracked，易在换机/清理时丢失）。
2. 若后续允许扩展，可考虑让 `@loop` 的多变量并列场景支持一次注入多个日期维度；当前设计维持"逐日只驱动一个 loop"，符合既定口径。
3. 其他未跟踪资产（计划文档、报告等）按既有节奏归档，本次未改动。
