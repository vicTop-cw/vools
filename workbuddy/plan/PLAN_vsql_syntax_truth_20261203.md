# vools.sql.vsql 对齐 SYNTAX 唯一真源 计划（2026-12-03）

> **唯一真源**：`E:/IDEProjects/AI/vsql-mbt/SYNTAX/vsql_syntax.md`（2026-12-03 15:01 定稿版，三方 Clip/vools/vsql-mbt 共同遵守）。
> 本文件**不复制语法定义**，只列本仓（vools = Python 参考实现 + 执行器）的差距与执行计划。
> 真源变更时先改 SYNTAX、三方齐动；本仓任何"超集宽容"不得反向污染其他两方。

---

## 0. 现状快照（2026-12-03 实测）

| 项 | 实测 |
|---|---|
| 真源版本 | SYNTAX 12-03 15:01（`git log`：f19248a/a553cd0/9405571/63082e9/af46fb6）；较 vools 侧 `PLAN_vsql_align_mbt_v2_20261202.md`（10:56）更新 |
| 基线测试 | `vools/tests/sql` 263 例全绿（72×3+47 点，无 F/E，exit=0）；工作区 `git status` 干净 |
| 既有对齐 | 11-29 Clip depgate/resgate；12-02 v2 语法（P1/P2）；12-03 lint/escape（P3）、project DAG（P4 部分）、D1–D9 分歧裁定 |
| 共享语料 | `vsql-mbt/tests/golden/` 168 文件（100–327 + `project/301–336`），真源归 mbt，本仓只消费 |

---

## 1. 审计差距矩阵（两路只读审计 + 主理人实证，逐条判定）

### 1.1 语法面（SYNTAX §1–§4）

| # | SYNTAX 条款 | 要求 | vools 实现 | 判定 |
|---|---|---|---|---|
| G1 | §4.6 `--@include` | 片段内联，render 期 `resolve_fragment` + 变量替换 | 全仓无 `resolve_fragment`；parser 仅作未知注解透传（`parser.py:731-739`） | **真缺失** |
| G2 | §4.13 `--@dep` | 顶层依赖声明（进闸门清单、不建边） | `parser.py:892` 的 `"dep"` 只是 `_parse_check` mode 头；Clip `vsql.py:500-509` 有独立分支 | **真缺失** |
| G3 | §3 双上下文 | `base_ctx` 不消费不校验；未绑定 `${X}` **原样透传** | 无 `base_ctx`/`flow_ctx` 建模；`namespace()`（`runtime.py:871-886`）注入 run_date 再被 ctx 覆盖，语义部分等价；但 `runtime.py:933-935` 未绑定抛 `KeyError`→`MissingVar` | **语义冲突**（真源透传 vs vools/Clip 硬报错，见 §2-A） |
| G4 | §4.7 `@save` | 裸路径兼容形态 + 堆叠合法（单条只产一文件） | 裸路径不支持（`parser.py:706-709`）；堆叠单值覆盖（`parser.py:433`, `plan.py:145`） | **真缺失** |
| G5 | §1 终结符 | `--@endloop` 兼容形态保留 | 仅 lint 白名单，parser 无弹栈处理 | **部分** |
| G6 | §4.1 `@run_<dialect>` | 五种方言后缀 + 名字归一（sparksql→spark / postgres→pg） | `parser.py:770` 硬白名单，未归一名 | **部分** |
| G7 | §1 方言发现 | `--config` > `project.yaml` > `~/.vsql/config.yaml` | `project.py:371-419` 仅读 project.yaml 一级；归一已实现 | **部分** |
| G8 | §4.12 `@dialect` | 未配置 runtime → `E_DIALECT_RUNTIME`；lint `W_DIALECT_UNKNOWN` | 用 `E_DIALECT_UNKNOWN`，无 `W_DIALECT_UNKNOWN` | **文案不符** |
| G9 | §4.1 `@var` / §4.2 `@loop` / §4.3 `@check` / §4.4 / §4.5 `@sql` / §4.8–§4.11 | 块式 var、paren loop、四模式 check、depgate/resgate、纯段命名、after/block/transform/sink | 12-02 P1 已落地 | **符合** |
| G10 | §2 六占位符 | `${X}` / `$${X}` / `$$` / `{{X}}` / `{{a${X}}}` / `{{$X}}` | D4 已修混合嵌套；逐格对拍已过 | **符合** |
| G11 | §4.14 未知注解 | 原样透传 + lint `W_UNKNOWN_ANNOTATION` | D3 已落 | **符合** |

### 1.2 静态检查 / DAG / 契约（SYNTAX §5–§7）

| # | 条款 | vools 实现 | 判定 |
|---|---|---|---|
| G12 | §6 检查码表（24 码） | 已实现 8、部分 4（parser 硬错、不可经 `lint:` 调级）、**缺失 12**（其中 9 码无任何行为） | **真缺失** |
| G13 | §6 `lint:` severity 配置 | `parse_project_yaml` 解析并存入 `graph.lint_severity`，但**无生产调用点传入 `lint_with_severity`，配置空转** | **真缺失** |
| G14 | §5 工程 DAG 三源边 | order 边、after 边、血缘不建边、传递冗余消除、直接前驱均符合；**缺 loop 组边**；节点键 `<file>#<idx>` vs 真源 `{名}/{名}__N` | **部分** |
| G15 | §7 plan.json 顶层 | vools = 单文件嵌套 `version/src/base_dir/source/vars/nodes`；真源 = 工程级扁平 `version/template/vars/loops/checks/statements/saves/segments`。`loops[]` 无 range 形态、`segments[]` 无 key、`statements[]` 结构完全缺失 | **契约不对等**（见 §2-B） |

---

## 2. 关键裁决（真源 > 旧计划立场；逐条登记偏差）

**A. 未绑定 `${X}`（G3）**：真源 §3 明确"base_ctx 不消费不校验、未绑定原样透传"，mbt 12-03 `a553cd0` 已落地；但 **Clip 生产实现 `vsql.py:1229-1231` 仍抛 `MissingVar`**。按用户"SYNTAX 唯一真值"指令，vools 对齐真源（透传 + `W_VAR_UNBOUND`），同步调整依赖硬报错的测试期望；Clip 的时序差登记为三方偏差项，**不代改 Clip**。理由：真源是三方共识产物，vools 是参考实现应率先对齐；Clip 生产在跑，跨仓改动另走 handoff。

**B. plan.json 契约（G15）— 用户裁决：完全重写为 SYNTAX 契约**：
- **产出侧**：`job_to_plan` 改为真源 §7 工程级扁平结构——顶层 `version/template/vars[]/loops[]/checks[]/statements[]/saves[]/segments[]`；`loops[]` 分 paren/range 两形态；`segments[]` 带 `key`/`transforms`/`sinks`/`dialect`；`statements[]` 带 `line/deps/partitions/full_table_scan/text`。**不再产出** `src/base_dir/source/nodes[]` 等旧嵌套键。
- **读取侧**：`plan_to_job` 仍认旧键（旧 plan 文件可装载），新键按真源解析；`version` 恒 1（真源规定 v1 只追加字段，本轮是 vools 产出结构换轨，非升版）。
- **下游适配**：`emitter` / `parallel` / `run_key`（依赖 `source` 字段）等改用新结构或经适配层取等值；逐处登记改动点，不得静默失效。
- **验收**：新 plan 与 mbt `tests/golden/**/*.plan.json` 归一化逐字段对齐；旧 plan 装载零回归；round-trip（`compile_text → job_to_plan → plan_to_job`）保持 emit_sql 逐字一致。

**C. `@save` 裸路径/堆叠（G4）**：真源 §4.7 明确列为**兼容形态 + 堆叠合法**；旧 vools 计划 §11 以"mbt 自造"为由拒绝吸收——该立场基于真源定稿前的状态，已过期。**按真源补齐**，不视为污染。

**D. `--@include` / `--@dep`（G1/G2）**：真源有定义、Clip 有 `@dep` 实现；vools 补齐属真差距，无裁决空间。

---

## 3. 实施阶段（FIST 串行，每步全门禁）

### P0 基线冻结
- 确认 SYNTAX 真源版本、基线 263 例全绿、工作区干净；本计划为唯一执行依据。

### P1 语法面补齐（G1/G2/G4/G5/G6/G8）
- `@include` 片段内联（parser + plan IR + render 期 resolve）；`@dep` 顶层声明（闸门清单、不建边）；
- `@save` 裸路径兼容 + 堆叠（单条只产一文件契约不破）；`--@endloop` parser 弹栈；
- `@run_<dialect>` 归一 + `@dialect` 错误码/警告对齐真源。
- 验收：新增单测覆盖各形态与错误码；既有 263 例零回归。

### P2 双上下文渲染（G3）
- 实现 `base_ctx`/`flow_ctx` 语义：未绑定 `${X}` 原样透传 + `W_VAR_UNBOUND`（排除循环变量）；
- `run_date <- run_date` 引用绑定（右值先 flow_ctx 后 base_ctx）以显式结构实现；
- 同步调整依赖 `MissingVar` 硬报错的测试期望（登记偏差 A）。
- 验收：真源 §2/§3 逐格对拍 + 新语料金样；双树零回归。

### P3 静态检查码与配置（G12/G13）
- 补齐 §6 缺失 12 码的行为与文案；parser 硬错 4 码保持错误级（经 `lint:` 仅调 severity，不改 fail-closed）；
- 打通 `lint:` severity 生产调用链（`graph.lint_severity` → `lint_with_severity`）。
- 验收：24 码 × 正反例成对单测；配置生效实证。

### P4 DAG 与 plan 契约重写（G14/G15）
- 补 loop 组边；节点键改真源形态 `{名}/{名}__N`（`<file>#<idx>` 仅保留在旧 plan 读取路径）；
- plan.json 按裁决 B **完全重写为真源扁平结构**：产出侧换轨（template/vars/loops/checks/statements/saves/segments）；读取侧双向兼容（旧 plan 仍可装载）；
- emitter / parallel / run_key 等下游逐处适配新结构，登记改动清单。
- 验收：与 mbt golden `*.plan.json` 归一化逐字段对齐 + round-trip emit_sql 逐字一致 + 旧 plan 装载零回归。

### P5 门禁与文档
- 共享 golden（100–327 + project/301–336）可解析率门禁 + 工程 DAG 对拍；
- 文档：`docs/sql/vsql_grammar_v2.md` 与 `plan_schema.md` 同步；本仓偏差登记；
- 最终报告落 `fist-mbt/reports/`，CHANGELOG / 工作日志更新。

---

## 4. 不变量（红线）

1. 语法定义**零复制**：判定引 SYNTAX 真源；本仓只实现，不在本仓文档另造语法。
2. plan.json **产出侧换轨为真源扁平契约，读取侧兼容旧 v1**：`SCHEMA_VERSION` 恒 1（换轨非升版）；旧 plan 文件必须仍可装载；未知键读取方忽略。
3. 本仓独有能力**不回退**：emitter 四方言 / ordinals / parallel / or-create / WITH 直通 / saveAsTable / 表返回语句。
4. 旧 golden 与全部既有用例（263 例）**零回归**；py3.6 兼容（禁 f-string/walrus）。
5. Runtime 仍**不 import pyspark**；tb_meta 运行时按需 import。
6. 范围纪律：只格式化本批次变更文件；无关 untracked 项记录但不改动。

## 5. 验收清单

- [ ] P0 真源版本 + 基线 + 工作区状态确认
- [ ] P1 语法面 8 项补齐（含 @include/@dep/@save 堆叠）
- [ ] P2 双上下文渲染 + 未绑定透传 + W_VAR_UNBOUND（偏差 A 登记）
- [ ] P3 检查码 24 码齐 + lint: severity 生效
- [ ] P4 loop 组边 + 节点键双轨 + plan v1 追加字段（偏差 B 登记）
- [ ] P5 golden 门禁 + 文档 + 报告 + 双树零回归

## 6. 风险

| 风险 | 对策 |
|---|---|
| 真源与 Clip 生产行为冲突（A） | vools 对齐真源；Clip 偏差登记 + handoff，不代改 |
| plan 产出侧换轨牵动下游（B 完全重写） | emitter/parallel/run_key 逐处适配并列清单；旧 plan 读取兼容保底；按 P4 单批验证 round-trip |
| 12 码补齐可能触发存量语料新失败 | 分批落地，每码正反例；必要处登记真源允许的可解析率 ratchet |
| mbt 侧仍在演进（12-03 三处对齐在途） | 本仓只对齐 SYNTAX 定稿条款，不追在途；真源变更时另起批次 |
