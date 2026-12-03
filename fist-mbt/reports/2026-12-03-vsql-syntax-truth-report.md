# vools.sql.vsql 对 SYNTAX 真源对齐 —— 封版归档报告（T0.6.2）

- namespace：`vsql-syntax-20261203`
- 计划：`workbuddy/plan/PLAN_vsql_syntax_truth_20261203.md`（三项裁决 A/B/C + §4 不变量 + §5 验收清单）
- 语法唯一真源：`E:/IDEProjects/AI/vsql-mbt/SYNTAX/vsql_syntax.md`（12-03 15:01 定稿，sha256 `b46a12b2…8ec314`）
- 执行：syntax-executor-gp（通用成员代行，can_write ACL），2026-12-03
- 结论：**12 叶 Omega 全链归档，§4 不变量 6/6、§5 验收清单 6/6 实测全绿，封版**。HEAD `e4080985`。

## 1. 提交清单（12 叶串行顺序）

| 叶 | 提交 | 内容 |
|---|---|---|
| T0.1.1 (P0) | `de28fa93` | 基线冻结报告 + 真源对齐计划落库；263 例基线 |
| T0.1.2 (P0) | `d9001dfd` | 真源 sha256 + HEAD + 263 例逐字输出独立复核节 |
| T0.2.1 (P1) | `edb714ee` | @include 片段内联 / @dep 顶层声明 / @save 裸路径与堆叠（裁决 C） |
| T0.2.2 (P1) | `74d16894` | --@endloop 弹栈 / @run 方言归一 / @dialect 错误码 / 配置发现顺序 |
| T0.3.1 (P2) | `a57cb8df` | base_ctx/flow_ctx 双上下文建模 + 未绑定 `${X}` 原样透传 + W_VAR_UNBOUND（裁决 A） |
| T0.3.2 (P2) | `4a9b0488` | run_date 引用绑定 + 六占位符逐格对拍 + MissingVar 测试改期望 + 偏差 A 登记 |
| T0.4.1 (P3) | `e878eed3` | SYNTAX §6 缺失 5 个 error 码 finding + 正反例单测 |
| T0.4.2 (P3) | `6d5ea974` | 6 个 warning 码 + lint: severity 生产调用链（DagGraph） |
| T0.5.1 (P4) | `12cae8a4` | plan 产出侧换轨 §7 扁平契约 + DAG loop 组边/双轨语义键（裁决 B，R3 修正） |
| T0.5.2 (P4) | `ae53b62b` | plan 读取侧旧 v1 双轨兼容 + 旧键 pg/run_file 归一 + emitter/parallel/run_key 下游适配清单 |
| T0.6.1 (P5) | `e4080985` | golden 可解析率 ratchet（65/80→72/81）+ project DAG 对拍 + 文档偏差同步 |
| T0.6.2 (P5) | 本报告 | 七段式封版报告 + CHANGELOG/工作日志 + 根 T0 Omega |

每叶均按 claim → omega_spec_create（description 原文，role=spec_author）→ execute →
omega_result_verify（role=verifier）→ submit → verify 完成；spec/result 均 approved、0 rejected。

## 2. §4 不变量核验（6/6）

1. **语法定义零复制**：语法判定一律引 SYNTAX §1–§8 条款号；`docs/sql/vsql_grammar_v2.md`
   已改真源指向 SYNTAX，逐字复制定义行脚本实测 = 0。**成立**。
2. **plan 产出侧换轨 + 读取侧兼容旧 v1**：`job_to_plan` 产出 §7 扁平契约、`version` 恒 1、
   不再产出 `src/base_dir/source/nodes[]`；`plan_to_job` 双轨装载新旧 plan、未知键忽略、
   `version!=1` PlanError；圆往返 `emit_sql` 逐字一致。**成立**（T0.5.1/T0.5.2）。
3. **本仓独有能力不回退**：emitter 四方言 / ordinals / parallel / or-create / WITH 直通 /
   saveAsTable / 表返回语句均保留；`test_emitter.py` + `test_vsql_ordinals_dialects.py` 全绿。**成立**。
4. **旧 golden 与 263 例零回归**：基线 263 → 本批 358（263 旧例 + 95 新增），
   py3.13/py3.6 双解释器均 358 passed 0 failed。**成立**。
5. **Runtime 不 import pyspark**：`import` 链 AST 检查通过，tb_meta 按需 import。**成立**。
6. **范围纪律**：只格式化本批次变更文件；Clip 不改、mbt 在途不追、冻结资产
   `.gitignore`/`vools/sql/backfill.py`/`tests/sql/g1g7` 未碰（git diff 校验）。**成立**。

## 3. §5 验收清单全勾（附实测证据）

- [x] **P0 真源版本 + 基线 + 工作区状态** —— 基线报告 `2026-12-03-vsql-syntax-baseline.md`：
  sha256 `b46a12b2…`、263 例 exit=0 逐字输出、git status 干净。
- [x] **P1 语法面 8 项补齐** —— T0.2.1/T0.2.2：@include/@dep/@save 裸路径堆叠（§4.6/§4.7）、
  endloop/run 方言/dialect 码；`test_vsql_include.py` / `test_vsql_save_stacking.py` /
  `test_vsql_v2_grammar.py` 全绿。
- [x] **P2 双上下文 + 未绑定透传 + W_VAR_UNBOUND** —— T0.3.1/T0.3.2：
  `test_vsql_dual_ctx.py` + 六格对拍；偏差 A 登记于 deviations 报告。
- [x] **P3 检查码 24 码齐 + lint: severity 生效** —— T0.4.1/T0.4.2：
  `test_vsql_lint_codes.py` 正反例；`DagGraph.lint_severity` → `lint_with_severity` 生产链。
- [x] **P4 loop 组边 + 节点键双轨 + plan §7 契约** —— T0.5.1/T0.5.2：
  `test_vsql_plan_flat_contract.py` + `test_vsql_project_dag.py`（语义键/组边）+ round-trip。
- [x] **P5 golden 门禁 + 文档 + 报告 + 双树零回归** —— T0.6.1/T0.6.2：
  conformance 72/81 + project DAG 301/305/307/315 逐字节；文档同步；本七段式报告。

## 4. 三项裁决与有意偏差（INTENTIONAL_DIFFS）

| 裁决/偏差 | 内容 | 证据 |
|---|---|---|
| **A 未绑定 `${X}`** | vools 对齐 SYNTAX §3 原样透传 + `W_VAR_UNBOUND`；Clip `vsql.py:1228-1231` 仍抛 MissingVar，**handoff 不代改** | deviations §A；`test_vsql_dual_ctx.py` |
| **B plan 换轨** | 产出侧完全重写 §7 扁平契约，读取侧双轨兼容旧 v1，`version` 恒 1；下游逐处适配清单（emitter/parallel/run_key） | deviations §B；`plan_schema.md` 适配清单 |
| **C @save 兼容形态** | 裸路径/堆叠按 SYNTAX §4.7 补齐，不视为污染；D8 4 语料转可解析 | deviations §C；`test_vsql_save_stacking.py` |
| D5 range-loop / mbt loop 无 `{` | mbt 自造形态（违其 R3），vools 不吸收；conformance allowlist 保留 9 项登记 | conformance `_UNPARSEABLE`；deviations §D |

## 5. 门禁表（双解释器）

| 门禁 | 结果 |
|---|---|
| Python 3.13 `pytest -o addopts="" -q vools/tests/sql` | **358 passed, 0 failed** |
| Python 3.6（.venv36，清 PYTHONPATH）同命令 | **358 passed, 0 failed** |
| py3.6 AST（禁 f-string/walrus） | 通过（全批次文件 AST 扫描 0 违规） |
| `git diff --check` | 通过 |
| 旧 golden 301/305/307/315 逐字节 | 一致 |
| 语法定义逐字复制行 | 0 |
| 冻结资产改动 | 0 |
| Omega 链（12 叶） | spec/result 全 approved，0 rejected |

## 6. 遗留与建议（登记，不在本轮范围）

1. **Clip MissingVar handoff（A）**：生产 `D:/work/Clip/Jump/common/vsql.py` 的未绑定变量硬报错
   仍与真源冲突；本仓只登记，另走跨仓流程，不代改。
2. **mbt 在途三处对齐（D5/D7/D8 形态）**：mbt 侧 range-loop / loop 无 `{` / @sql 内联仍在演进；
   本仓只对齐 SYNTAX 定稿条款，不追在途；真源变更时另起批次。
3. **plan.json 逐字段对拍**：按可达性 ratchet（loop 不含 mbt 私有 `start`/`end`）；mbt golden
   全字段对拍待其在途契约定稿后另起批次。
4. **可解析率 ratchet**：72/81 基线已锁；新增语料若不可解析须先登记 allowlist 理由再同步规模。

## 7. 来源

- 真源：`E:/IDEProjects/AI/vsql-mbt/SYNTAX/vsql_syntax.md`（§1–§8）
- 计划：`workbuddy/plan/PLAN_vsql_syntax_truth_20261203.md`
- 基线/偏差：`fist-mbt/reports/2026-12-03-vsql-syntax-baseline.md`、
  `fist-mbt/reports/2026-12-03-vsql-syntax-deviations.md`
- 实施文档：`docs/sql/vsql_grammar_v2.md`、`vools/sql/vsql/plan_schema.md`
- 测试门禁：`vools/tests/sql/`（conformance / project_dag / plan_flat_contract /
  lint_codes / dual_ctx / include / save_stacking / emitter / roundtrip）
- 任务树：FIST namespace `vsql-syntax-20261203`（19 任务 = 1 根 + 6 W + 12 叶）
