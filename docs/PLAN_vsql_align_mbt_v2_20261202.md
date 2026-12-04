# vools.sql.vsql 对齐 vsql-mbt v2 语法与能力 计划（2026-12-02）

> **真源**（唯一，2026-12-03 升格）：`../vsql-mbt/SYNTAX/vsql_syntax.md`（**vsql 语法唯一真源**：词法/占位符/双 ctx/全部注解/错误码/plan 契约）。
> 历史引用（已被真源取代，仅存档）：`../vsql-mbt/PLAN_DAG_MODES_20261201.md`、`../vsql-mbt/docs/GRAMMAR_NOTES.md`。
> ＋ `../vsql-mbt/PLAN_SYNC_SINK_TRANSFORM_DIALECT_20261202.md`（`@transform` / `@sink` / `@dialect`）
>
> **本仓定位**：`vools/sql/vsql/` 是 **Python 侧参考实现**（parser / runtime / emitter / ordinals / plan / parallel）。
> 三方分工：Clip = 生产执行实现；vsql-mbt = 编译前端 + jvm-runtime 载体；**本仓 = py 库参考实现**，三方互为 parity 校验。
> 本文件只列本仓范围；语法定义**不在此复制**（防漂移）。
>
> **关联**：`PLAN_vsql_align_clip_20261129.md`（检查站对齐，已完成）；`PLAN_FOLDER_ORCH_20261201.md`（**需修正，见 §5-S2**）。

---

## 1. 目标

把 `vools/sql/vsql/` 的**语法面与 IR** 对齐到 vsql-mbt **v2**（2026-12-01 冻结、2026-12-02 的 transform/sink/dialect 增量），
并接入**跨实现一致性门禁**（以 vsql-mbt 金样为共享语料，双跑逐字节比对）。

不动的：本仓独有能力（emitter 四方言 / ordinals 展开 / parallel 执行器 / `insert ... or create` / `WITH` 直通 / `saveAsTable` 兜底 / 表返回语句）**全部保留不回退**。

---

## 2. 现状快照（2026-12-02，实测）

| 项 | 实况 | 证据 |
|---|---|---|
| 模块 | `errors.py` / `parser.py`(40KB) / `runtime.py`(46KB) / `emitter.py`(8KB) / `ordinals.py`(12KB) / `plan.py`(5.5KB) / `parallel.py`(22.5KB) | 目录清单 |
| 注记分派 | `var` L217 / `loop` L269 / `sql` L307 / `save` L314 / `check` L329 / `depgate` L335 / `resgate` L339 | `parser.py` 行号 |
| plan IR | **plan.json v1 定案**（`SCHEMA_VERSION = 1`，`plan.py` L23）；`VarDef.kind ∈ str/file/expr/run/run_file` + `pg` + `expr` + `mapping`；`Node.kind ∈ segment/loop` | `plan_schema.md`、`plan.py` |
| 检查站 | `meta/assert/tb/result`（11-29 已对齐 Clip） | `plan_schema.md` §v1 兼容规则 |
| 占位符 | runtime 已有 `$X`/`${X}` 归一 + `$$X`/`$${X}`/`$$`/`{{`/`}}` 掩码还原（L61/L183） | `runtime.py` |
| 缺 | `@transform` / `@sink` / `@dialect` / `--@after` / `--@block` / `--}` / `@var` 块式 / `@run_<方言>` / `loops.mode` / `legacy` 检查模式 / 静态 lint 规则集 / 工程级 `project.py` | grep 分派无命中 |
| **工作区** | **有在途未提交改动**：`vools/sql/vsql/{parser,plan,emitter,ordinals,parallel}.py` + `plan_schema.md` + `tests/sql/test_vsql_api_sync_g1_g7.py` + `pyproject.toml` ×2 + `.gitignore` | `git status --short` |
| 共享语料 | `vools/tests/sql/golden/` **目录存在但无金样文件** | 目录清单 |

---

## 3. 差距矩阵（v2 能力 × 本仓）

| # | v2 能力（vsql-mbt） | mbt 状态 | vools 现状 | 差距 | 优先级 |
|---|---|---|---|---|---|
| 1 | `@var` **块式** `--@var { NAME <- 'x' / <- expr / <~ 'p' [K="v"] --}`（置顶唯一、内联形态） | ✅ | ❌ 仅行式 | **新增** | P1 |
| 2 | `--}` **统一终结符**（闭合 `@var{`/`@block`/`@loop`） | ✅ | ❌ 仅 `--@endloop` | 新增（保留 endloop 兼容） | P1 |
| 3 | `--@block <名> { … --}`（原子段、可寻址） | ✅ | ❌ | 新增 | P1 |
| 4 | `--@after <file>[#N / #[..] / #段名]`（堆叠去重、吸附紧随段） | ✅ | ❌ | 新增 | P1 |
| 5 | `@transform` / `@sink` / `@dialect` 段修饰（校验不执行） | ✅（12-02） | ❌ | 新增（`--@etl` **不引入**） | P1 |
| 6 | `@run` 家族：`@run` + `@run_sqlite/pg/mysql/oracle/spark`；IR 用 `dialect`+`run_form` | ✅ | ⚠️ `kind=run/run_file` + `pg` 布尔 | 扩字段（**旧键读取兼容**） | P1/P2 |
| 7 | 检查站 `legacy` 模式（v0 `<target> <op> <expected>`） | ✅ | ❌ | 新增（+`W_CHECK_LEGACY`） | P3 |
| 8 | `loops.mode = static|dynamic`（字面量 ≤100 static，超出/非字面量 dynamic） | ✅ | ❌ | 新增 | P2 |
| 9 | 占位符转义 `$$`→`$` / `$${X}`→`${X}` / `{{X}}`→`{X}`（escape-wins） | ✅ | ⚠️ runtime 有掩码机制，**语义对齐待逐格核** | 对拍并补缺 | P3 |
| 10 | plan.json **段级** `segments`（transform/sink/dialect）+ `kind=block` + `loops.mode` + `after` | ✅ | ❌ | 追加键（**不升 version**） | P2 |
| 11 | 静态 lint 规则集：`E_ORDER_CONFLICT` / `W_UNCOVERED_DEP` / `E_SQL_DUP` / `E_LOOP_LIMIT` / `E_SAVE_NO_WRITE` / `E_PARALLEL_VAR` + severity 配置 | ✅ | ❌（本仓为执行器，无静态 lint 模块） | 新增 `lint.py` 或并入 parser 校验 | P3 |
| 12 | `lineage_json`（血缘辅助，不建边） | 🚧 mbt 在途（T0r7） | ❌ | 预留键，待 mbt 定稿后填 | P4 |
| 13 | 工程级 `project.yaml` + `build_project` + 段序 DAG + **直接前驱最小化** | ✅ | ❌（`PLAN_FOLDER_ORCH` 只列了待办） | 新增 `project.py` | P4 |
| 14 | **共享 golden 门禁** | 100–327 + `project/301–336` | ❌ 目录空 | 接入双跑对拍 | P4 |

---

## 4. 实施步骤

### P0 清盘与契约冻结（前置，必须最先做）

- **S1** 在途改动先落库：跑 `python -m pytest vools/tests/sql -q` 取基线；把现存的 `M` 文件按主题分笔提交（**不混提**；`plan_schema.md` 与其实现同笔）。
- **S2** 修 `PLAN_FOLDER_ORCH_20261201.md`（**当前指向已归档文件，且含已废弃的 `--@node`**）：
  - 指针改指 `../vsql-mbt/PLAN_DAG_MODES_20261201.md`；
  - **删除 `--@node` 条目**（v2 已废弃，段名统一来自 `@sql` / block 名 / `file#idx`）；
  - 金样改指 `vsql-mbt/tests/golden/`（100–327）＋ `tests/golden/project/`（301–336）。
- **S3** 冻结：本文件为该增量计划的唯一执行依据。

**验收**：`pytest vools/tests/sql` 基线绿；`PLAN_FOLDER_ORCH` 无 `--@node`、无归档路径；`git status` 干净（除本计划文件）。

### P1 语法面（P1 一次交付，避免半成品）

> **状态：已完成（2026-12-02）**。实测读数：新增用例 `vools/tests/sql/test_vsql_v2_grammar.py` **32/32**；
> 包内树 `vools/tests/sql` = 166 例 / 2 失败（均为 §9-D1 的基线既有 Clip 侧 parity，非本仓回归）；
> 根树 `tests/sql`（Clip 对齐面）= 203 例 / 0 失败。失败集合级对账：基线 11 → 现在 2，集合差为空。
> 交付说明：**S4 经侦察确认本仓早已是块式**（`@var { … }` + 体内 `@run/_pg`），其真实差距（行尾 `;` 可省、
> 统一终结符）分别并入「语法放宽」与 S5；因此实际实施为 **S5→S6→S7→S8→S9** 五步。

- **S4** `@var` 块式（含 `<-`/`<~`、内联、置顶唯一、`E_VAR_*` 错误码）。
- **S5** `--}` 统一终结符（`@var{`/`@block`/`@loop` 三处；野生 `--}` ⇒ `E_BLOCK_UNMATCHED`；`--@endloop` 兼容保留）。
- **S6** `--@block <名> { … --}`（Segment `kind=block`，原子段 + 名称可寻址）。
- **S7** `--@after`（四形态解析 + 段吸附 + 堆叠去重；`E_AFTER_SYNTAX/OUTSIDE/SEG`）。
- **S8** `transform/sink/dialect` 段修饰（按 `PLAN_SYNC_SINK_TRANSFORM_DIALECT_20261202.md` §3 语法与键校验；**不做 `--@etl`**）。
- **S9** `@run` 家族方言化（`dialect`/`run_form`；**旧 `pg`/`run_file` 读取兼容**：`pg=true`→`dialect="pg"`，`kind=run_file`→`run_form="file"`）。

**验收**：新增单测覆盖四形态/错误码矩阵；`pytest vools/tests/sql` 全绿；**既有 Clip 对齐测试（`test_vsql_api_sync_g1_g7.py`）零改动通过**。

### P2 IR 追加（plan.json 仍 v1）

> **状态：已完成（2026-12-02）**。实测：新增用例（含 P2 三格）**35/35**；包内树 `vools/tests/sql` = **169 例 / 2 失败**
> （均为 §9-D1 基线既有 Clip 侧 parity）；根树 `tests/sql` = 203 例 / 0 失败。
> 实施要点：`vars.dialect/run_form`；段级 `kind="block"` + `transforms`/`sinks`/`dialect`/`after`；loop `mode`（字面量 ≤100 → static，其余 dynamic）。
> 4 份 check-align 金样按测试同口径（`sort_keys`）重生成，**键级差异复核 = 每份仅 +4 追加键**（无改值/无缺键）。
> `lineage` 按 §S12 **仅预留不产出**（待 vsql-mbt T0r7 定稿）。
> 过程中自造缺陷一处并已修：重写段字典时漏掉 `"line": n.line`（round-trip 行号归 0），由 `test_plan` round-trip 照出。

- **S10** `VarDef` 追加 `dialect` / `run_form`（旧键 `pg`/`expr` 保留输出，读取侧两者都认）。
- **S11** `Node` 追加：`kind="block"`、段级 `transform/sink/dialect`、`loops.mode`、`after`。
- **S12** `lineage` 预留键（空占位，待 mbt T0r7 定稿）。

**验收**：plan.json round-trip（`job_to_plan → plan_to_job`）逐字一致；**旧 plan 文件（不含新键）仍可装载**（fail-closed 规则不破）。

### P3 语义与静态检查

> **状态：已完成（2026-12-03）**。实测：新增用例 `vools/tests/sql/test_vsql_v2_lint_escape.py` **28 通过 / 1 xfail**；
> 包内树 `vools/tests/sql` = **198 例 / 2 失败**（仍为 §9-D1 基线既有 Clip 侧 parity，失败集合零新增）；
> 根树 `tests/sql` = **203 例 / 0 失败**（与 P2 基线逐项一致）。
> 实施要点：S13 `_parse_check` 的「未识别 mode 头 + 非 k=v/skip/wait」判定为 `legacy`（`target`/`op`/`expected`
> 三元组对齐 `core/check_parse.mbt` + `emit/plan.mbt::legacy_triplet`），运行时不做闸门、由 lint 报 `W_CHECK_LEGACY`；
> S14 新增 `vools/sql/vsql/lint.py`（`LintFinding`/`LintReport`/`lint`/`lint_with_severity`/`render_lint_text`
> + 六码 + `W_CHECK_LEGACY`）+ `runtime.writes_of` 辅助；S15 修 `_mask_escapes` 的 `{{...}}` **成对**语义
> （对齐 `core/render.mbt::write_brace_escaped`：无配对 `{{` / 孤立 `}}` 保持字面量）。
> 遗留：`E_SQL_DUP` 在本仓 `validate()` 已先期致命（lint 规则作纵深防御，单测手工构造 Job）；混合嵌套
> `{{a${dt}}}` 混合嵌套**已修（vools 侧复裁，见 §9-D4）**：花括号含 `$` 保字面 + 内部 `${X}` 照换。

- **S13** 检查站 `legacy` 模式 + `W_CHECK_LEGACY`。
- **S14** 静态 lint 规则集（第 11 项六码）+ `lint:` severity 配置块。
- **S15** 占位符转义逐格对拍（`$$` / `$${X}` / `{{X}}` / 混合嵌套），与 mbt `escape-wins` 语义一致。

**验收**：规则码 × 正反例成对单测；逃逸语料逐字节对拍通过。

### P4 工程级与一致性门禁

> **状态：部分完成（2026-12-03）**。已交付 **S16**（`vools/sql/vsql/project.py`：`build_dag` / `lift_dag`
> / `render_dag_text` / `dag_to_dict` / `scan_project` / `build_project` / `parse_project_yaml`，对齐
> `emit/dag.mbt`：三源边→传递冗余消除（直接前驱）→`E_AFTER_UNKNOWN`/`E_AFTER_SEG`/`E_CYCLE`）与
> **S17 的 project 切片**（`test_vsql_project_dag.py` 对 vsql-mbt `tests/golden/project/**` 逐字节对拍
> **301/305/307/315** + 309 错误三连）。
> 实测：新增用例 **22/22**；包内树 **220 例 / 2 失败**（仍为 §9-D1 基线既有 Clip 侧 parity，失败集合零新增）；
> 根树 **203 例 / 0 失败**。
> **已收尾（2026-12-03 补充）**：**S18** 完成——`docs/sql/vsql_grammar_v2.md` 落盘、`docs/sql/index.md` 与 `docs/MODULES.md`（公开符号 48→**75**）同步；**打包核验**：`setuptools` 直构 wheel `vools-0.9.1` 成功，解包确认 `vools/sql/vsql/{project,lint}.py` 与 `plan_schema.md` 均在 wheel 内（无 0.9.0 式漏打）。
> **S17 收敛版门禁**落地（D6 裁定后口径）：`test_vsql_conformance.py` = 语料**可解析率**（65/80 基线 + 15 项 allowlist ratchet：range-loop 6 / `@save` 形态 5 / `@sql` fragment-ref 3 / 其它 1）；工程 DAG 逐字节对拍见 `test_vsql_project_dag.py`（301/305/307/315 + 309 通过）。
> **未做（受 D6 影响，非本仓范围）**：mbt 的 `emit_sql`/`deps`/`plan` 契约**不移植**（见 §9-D6）。

- **S16** `project.py::build_project(root, dialect) -> Plan`：扫 `project.yaml` + `**/*.vsql`；段序边 + loop 组边 + `--@after` 显式边 → **传递冗余消除（直接前驱）**；`E_AFTER_*` / `E_CYCLE` 校验。
- **S17** **共享 golden 门禁** `tests/sql/test_vsql_conformance.py`：
  - 语料：`vsql-mbt/tests/golden/**`（100–327）＋ `tests/golden/project/**`（301–336）；
  - 对拍项：① `emit_sql` 输出逐字节；② `plan.json` 归一化后（键序无关、行尾 LF、路径 POSIX）逐字段；③ 错误码与行号。
- **S18** 文档与打包：`pyproject.toml` 收新模块（吸取 0.9.0 漏打 parallel/ordinals/plan 的教训）；新增 `docs/sql/vsql_grammar_v2.md`；`plan_schema.md` 追加键表。

**验收**：301–336 与 100–327 双跑全绿；`vools` 打包后 `import vools.sql.vsql` 全符号可用。

---

## 5. 边界与不变量

1. **plan.json v1 只追加**：字段不改名/不删除；读取方忽略未知键；破坏性变更才升 version。
2. **本仓独有能力不回退**（emitter 四方言 / ordinals / parallel / or-create / `WITH` 直通 / saveAsTable）。
3. **零复制语法定义**：语法判定一律引 mbt 真源；本仓只实现。
4. **`--@etl` 不引入**（Clip 已删除）；`--@node` **不引入**（v2 已废弃）。
5. **执行语义保留**：本仓是执行器 + 参考实现，`@run` 求值等运行时行为**照旧实现**（与 mbt 的"零执行"定位不同，互不冲突）。
6. 三方 parity：Clip / vools-py / vsql-mbt 以**同一份 golden** 互为校验，任何一方改语义必须三方齐动。

---

## 6. 风险与回退

| 风险 | 对策 |
|---|---|
| **工作区在途改动**（5 个 py + plan_schema + 测试 + pyproject） | S1 先落库再动；否则后续 diff 混提、责任不清 |
| **mbt 侧仍有并发线**（atomcode 在做 T0r7 血缘） | 本计划 P4-12 只预留键；不追在途语义 |
| 指针文件过时（指向已归档的 `PLAN_FOLDER_ORCH`） | S2 立即修；否则后来者按旧规范实现 `--@node` |
| 新语法与本仓既有行式 `@var` 冲突 | 行式**保留兼容**（与 mbt 一致：只打弃用标记，不硬删） |
| plan v1 被误升版 | S10–S12 一律追加；`SCHEMA_VERSION` 保持 1；加断言锁死 |
| golden 归属混乱 | vsql-mbt 为**语料真源**；本仓与 Clip 只消费、不各自复制 |

---

## 7. 验收清单

- [ ] S1 在途改动落库，`pytest vools/tests/sql` 基线绿
- [ ] S2 `PLAN_FOLDER_ORCH` 指针改指 `PLAN_DAG_MODES`，`--@node` 条目删除
- [ ] S4–S9 语法五件（块式 var / `--}` / `@block` / `@after` / transform·sink·dialect / `@run` 家族）全绿
- [ ] S10–S12 plan.json 追加键落地，新旧 plan 装载均通
- [ ] S13–S15 `legacy` 模式 + 六条 lint 码 + severity + 逃逸语义对拍
- [ ] S16 `build_project` 出 plan，段序 DAG + 直接前驱最小化
- [ ] S17 共享 golden 双跑（100–327 + project/301–336）逐字节 / 归一化全绿
- [ ] S18 文档与打包收口

---

## 9. 已登记分歧（P1 实现中发现，2026-12-02）

| # | 分歧 | 现状 | 处置 |
|---|---|---|---|
| D1 | `@var` 条目**行尾 `;`** / 块收尾 | **实测**：Clip 要求条目必带 `;`、块必须 `--}` 收尾（裸 `}` → `变量定义必须以 ; 结尾`）、**不认行式 `--@var a b`**、**不认 `--@endloop`**；vools 宽容（`;` 可省、`}` 可收尾、`--}` 可）；mbt 块式 `;` 可省、`--}` 收尾、另支持行式（deprecated）。 | **裁定（2026-12-03）**：规范形态 = `--@var { 条目(必带 `;`) --}` + `@loop … --}`（**三方交集**）。**产品代码零改**；把 `SAMPLE` 两处裸 `}` 改 `--}` → 两个 A2.1 parity 测试**真跑复绿**（非 skip）。vools/mbt 的「`;` 可省 / `}` 收尾 / mbt 行式」保留为**超集宽容**（不改变共享输入的 DAG，故不构成「不一样」）；Clip 不改。 |
| D2 | 测试树有**两套** | 根 `tests/sql`（203 例，旧树）与包内 `vools/tests/sql`（148→166 例，11-30 批次起的同族） | 本次 v2 语法用例落**包内树**（`test_vsql_v2_grammar.py`）；两棵树需一次合并/口径统一（登记为后续清理项）。 |
| D3 | **未知注解**的处置 | vsql-mbt：未知 `--@x` 一律 **Raw 透传**（scan.mbt 兜底，golden 110 铁证：`--@note …` 进 statement text 与渲染 SQL）；本仓原为**严格报错**。 | **裁定（2026-12-03）**：**对齐 mbt——透传**。理由：解析失败即无 DAG，直接破坏「同一份 vsql 三方都出 DAG」；改 vools（可改仓）。已实现：`parser` 未知注解分支改为并入段正文（含历史 `--@etl`）；笔误防呆改由 lint `W_UNKNOWN_ANNOTATION` 承担（新增规则）。 |
| D4 | `{{...}}` 内嵌 `${X}` 的混合嵌套 | `{{a${dt}}}`：mbt 渲染为 `{{a2026-11-28}}`（按 `$` 切块 → 花括号保字面 + 变量照常替换）；本仓原给 `{{a{dt}}}`（`vicText.formatEx` 的 `(?!})` 前瞻）。 | **裁定（2026-12-03，复裁：已修）**：`_mask_escapes` 改为成对掩码 + 「内容含 `$` 则花括号保字面」，并在 `render` 内解析花括号内的 `${X}`（对齐 mbt 切块）。实测 `{{a${dt}}}`→`{{a2026-11-28}}`、`{{$X}}`→`{{$X}}`（不带花括号的 `$X` 保字面，同 mbt）、花括号内缺变量照抛。附带修真：`{{$$X}}` 不再残留内部占位符（还原改反向）。全量双树零回归（PKG 232/0、ROOT 203/0）。 |
| D5 | **@loop 语法**：文档本仓=paren，mbt 实现+金样=range | **实测发现 mbt 自相矛盾**：`scan.mbt` 只认 `--@loop <名> in A..B`（golden 105/303/306/308/317 在用），但 **mbt 自家 `AGENTS.md` §4 速查表**明确写 `--@loop [名](var[, 'sep']) [parallel_work_id=".."] { … --}`（**paren**），与 `GRAMMAR_NOTES.md`/`PLAN_DAG_MODES §F5` 一致——**vools/Clip 实现的正是这版**。 | **裁定（2026-12-03）**：canonical `@loop` = **paren**（Clip 生产 + vools + mbt **自家 AGENTS/文档**三方一致）→ **mbt 实现与金样是自造**（违其 AGENTS **R3「不自造语法」**）。动作落 **mbt**（§11 handoff）；**vools / Clip 不动**。 |
| D6 | **输出契约不对等（S17 前提）** | mbt 金样 `.sql` / `.deps.txt` / `.plan.json` 是 mbt **自己的** render（注解行**透传为注释**）/ **语句级依赖图**（`S1: read …`/`S1 -> t [write]`）/ plan（`statements[]` 带 `deps/partitions`, `segments[].key`）；vools 的 `emit_sql`（加 `-- =====` 段头、**吞掉注解行**）/ `deps()`（**平铺读表列表**）/ `job_to_plan`（`nodes[]` 带**原文 text**，无 statements/checks/saves）是**另一套契约**。 | **实测**：emit_sql **8/14** 逐字节 match（05/14 差异=段头+注解行）；deps **0/8**（形态完全不同）；plan.json **键集零交集**。→ S17 原口径「100–327 逐字节/逐字段对拍」**前提不成立**。**裁定（2026-12-03）**：S17 **收敛为**「语料**可解析率**门禁 + **工程 DAG** 逐字节对拍」（当前唯一直接可比契约，S16 已过 301/305/307/315）；**不移植** mbt 的 render/deps/plan 契约进 vools（无生产需求、改动面大、逆「最小」）。 |
| D7 | **`@sql` 语义分裂** | 现网（Clip/vools）= **段命名**（`--@sql 名`，合法标识符、文件内唯一）；mbt `scan.mbt:359-365` = **片段内联**（`--@sql 07_frag.sql` → 读文件内联）**兼任段名**（`scan.mbt:1047`）。mbt 金样 07/08/407 用 `.sql` 路径形态。 | **裁定（2026-12-03）**：以 mbt 自家 **AGENTS.md R3「不自造语法——`@sql` 文法语义一律沿用现网」** + §4 速查为准 → **canonical = 段命名（现网/vools）**；mbt 的片段内联属**自造**（违 R3）。**vools 不动**；动作在 mbt。 |
| D8 | **`@save` 形态分歧** | 现网（Clip/vools）+ mbt 自家 `GRAMMAR_NOTES §12` = 两形态 `--@save dir:'目录'` / `--@save '/path/f_${VAR}.sql'`（引号路径）；mbt 金样 06/106/121/409/414 用**裸路径**（`--@save out/t1.sql`），106 还**堆叠**两条。 | **裁定（2026-12-03）**：以现网 + mbt 自家文档为准 → **canonical = `dir:`/引号路径两形态**（vools 已实现）；mbt 金样的裸路径/堆叠属**自造**（违 R3）。**vools 不动**；动作在 mbt。 |
| D9 | **deps 读边口径**（Clip/vools vs mbt） | Clip/vools = **全局 `db.table` 扫描**（含非 FROM/JOIN 的点号引用，如 `struct.field`、无声明别名的 `a.b`、`merge into` 目标）；mbt `analyze/deps.mbt` = **只取 FROM/JOIN 目标**。另 `_FROM_JOIN` 有**贪心把 `join` 当上一表别名**之瑕（`from a join b` 时 `join` 被吃成 alias → 多 join 时后续表别名不捕获 → `b.x` 泄漏）。 | **实测**：`deps_of("select a.b, c.d from db.t")` → vools `['a.b','c.d','db.t']`（mbt 应仅 `['db.t']`）。**裁定（2026-12-03）**：**不改**——vools 受 **a2_1 Clip-parity 硬约束**（Clip = 生产在跑；改即破 parity，见 test_vsql.py::test_a2_1/_guard_readonly_and_deps）。登记为「Clip↔mbt 输出契约不同」的子项（与 §9-D6 同族）。**动作（若要对齐）= mbt 侧改**。 |
| D10 | **`E_VAR_UNDEFINED` 码名** | SYNTAX §3.1 正文写 strict 下未绑定变量报 `E_VAR_UNDEFINED`；但 **§6 码表未列该行**（只列 `W_VAR_UNBOUND`）——**真源自相缺行**。HANDOFF §4.0 又写「抛 `MissingVar`」。 | **裁定（2026-12-03）**：vools 用异常类 **`MissingVar`** 且带 **`code = "E_VAR_UNDEFINED"`**（类名沿 Clip/HANDOFF，码名沿 SYNTAX §3.1）。**动作 = mbt 侧**：SYNTAX §6 码表补 `E_VAR_UNDEFINED` 行，消除真源缺行。 |

## 8. 附：本计划立即可执行的第一刀

**S1 + S2**（半天，无需任何设计决策）：
1. `pytest vools/tests/sql -q` 记基线 → 按主题分笔提交在途改动；
2. 修 `PLAN_FOLDER_ORCH_20261201.md` 指针（改指 `PLAN_DAG_MODES_20261201.md`、删 `--@node`、金样改 100–327 + project/301–336）。

---

## 10. 对齐裁定（2026-12-03，agent 代裁）

**标准（用户给定）**：① 三方同一份 vsql 都能正确出**任务 DAG** 且**一样**；② **改动面最小**；Clip 生产在跑（尽量不动），vools/mbt 可改。

**判据澄清**：「一样」判在 **DAG** 上——D3/D5 会让某方**解析失败→根本没有 DAG**（必须动）；D1/D4 只影响**渲染 SQL 文本**、不动 DAG 结构（可降级/登记）。

| 分歧 | 裁定 | 落点 | 本轮状态 |
|---|---|---|---|
| D1 `@var`/块收尾 | 规范形态 = `--@var { 条目(必带 `;`) --}` + `--}` 收尾（三方交集）；宽容项不追平 | 只改测试 fixture（`SAMPLE` 两处 `}`→`--}`），**产品零改** | ✅ 已落 |
| D3 未知注解 | **对齐 mbt：原样透传**；防呆改由 lint `W_UNKNOWN_ANNOTATION` 点名（解析失败=无 DAG，必须动） | **vools**（可改仓） | ✅ 已落 |
| D4 `{{a${dt}}}` | **已修（vools 侧复裁）**：花括号含 `$` 保字面 + 内部 `${X}` 照换（对齐 mbt 按 `$` 切块） | **vools** | ✅ 已落 |
| D5 `@loop` 语法 | canonical = **paren**（Clip 生产 + vools + mbt **文档**一致）；mbt 的**实现 + 金样**是漂移 | **mbt** 补 paren（跨仓） | 登记（mbt） |

**可复跑取证**（Clip = `D:/work/Clip/Jump/common/vsql.py`，只读）：

- Clip `@var`：`--@var {\n A <- 'x' ;\n--}` ✅；裸 `}` ❌「变量定义必须以 ; 结尾」；条目无 `;` ❌；`--@var A 'x'` 行式 ❌「@var 语法错」；内联 `--@var { A <- 'x' ; }` ✅。
- Clip `@loop`：`… --}` ✅；裸 `}` ❌「E_LOOP_UNCLOSED」；`--@endloop` ❌「未知注解 @endloop」。

**vools 本轮产出**：`parser` 未知注解透传（含历史 `--@etl`）；`lint` 新增 `W_UNKNOWN_ANNOTATION`；`SAMPLE` 两处 `}`→`--}`。
实测：包内树 **222 例 / 0 失败**（原 2 个 D1 parity **真跑**复绿，非 skip）、根树 **203 / 0**。

**移交 mbt 待办**：D5 → `core/scan.mbt` 增 paren-loop 分支（`(VAR[, 'sep'])` + `var/sep` 迭代 + plan `loops[]` 增字段），range 保留；D4（可选）→ 补 `{{a${dt}}}` golden 锁定真值防漂移。

---

## 11. mbt 侧改动计划（handoff，2026-12-03）

> 依据 §10-D5 裁定：canonical `@loop` = **paren**；mbt 的**实现 + 金样**是漂移。以下为**可执行改动计划**，交 vsql-mbt 仓按自身 FIST/ACL 流程执行（**本仓不代改 mbt**）。

**目标**：让 vools/Clip 的 `--@loop 名(VAR[, 'sep']) [parallel_work_id="…"] { … --}` 能被 vsql-mbt 正确解析 → **同一份 vsql 三方出一致的任务 DAG**。

**改动点（vsql-mbt 仓）**

1. `core/scan.mbt` 的 `--@loop` 分支：在现有 range 分支旁**新增 paren 分支**——`--@loop <名>(<VAR>[, '<sep>'])`（`sep` 缺省 `,`），闭包由 `--}` / `--@endloop` 收（与现有一致）。
2. `core/scan.mbt` `LoopSpec`：paren 款增 `var` / `sep` 字段；range 款保留 `start` / `end`。
3. `emit/plan.mbt` `loops[]`：paren 款落 `{name, var, sep, line, end_line, mode}`；range 款保留 `{name, start, end, …}`。→ 与 vools `job_to_plan` 的 `loops[]`（`name/var/sep/line/mode`）对齐。
4. `analyze/lint.mbt`：`E_LOOP_*` 按形态分流（range → `E_LOOP_RANGE`；paren → `E_LOOP_NAME` / `E_VAR_UNDEFINED`）。
5. 金样：新增 paren-loop 用例（建议编号 `105b_plan_loops_paren`），期望 plan `loops[]` 含 `var`/`sep`；**range 金样（105/303/306/308/317）原样保留**（mbt 私有扩展）。
6. 文档：`GRAMMAR_NOTES.md` / `PLAN_DAG_MODES §F5` **已是 paren，无需改**；仅补一句「range 形式为 mbt 私有扩展，非三方规范」。

**验收（mbt 侧）**：`moon test --target all` 全绿；新增 paren 金样 + 既有 range 金样同绿；同一份 paren vsql 在 mbt 出的 `loops[]` 与 vools `job_to_plan` 逐字段一致。

**可选（D4 护栏）**：`tests/golden/project/` 增一格 `{{a${dt}}}` → 期望渲染 `{{a2026-11-28}}`，锁死该格真值防未来漂移。

**D7 / D8（同裁定，动作均在 mbt）**

- **D7 `@sql`**：现网 / AGENTS-R3 语义 = **段命名**；mbt 的**片段内联**（`--@sql <file>`，`scan.mbt:359-365`）属自造。改法：`--@sql <名>` 收敛为**纯命名**（识别标识符）；如需片段内联，**另立注解**（如 `--@include <file>`）。金样 07 / 08 / 407 改命名形态或迁新注解。
- **D8 `@save`**：canonical = `--@save dir:'目录'` / `--@save '…sql'`（**引号**）两形态（同现网 + mbt `GRAMMAR_NOTES §12`）；mbt 金样 06 / 106 / 121 / 409 / 414 的**裸路径**改引号形态，**堆叠两条**（106）按「`dir:` 每段出一个文件」契约收敛。
- **依据**：mbt 自家 **`AGENTS.md` R3「不自造语法：`@var`/`@loop`/`@check`/`@depgate`/`@resgate`/`@sql`/`@save`/`parallel_work_id`/`@run` 系列文法与语义一律沿用现网」** + §4 速查表（`@loop` = paren）。**三条自造（D5/D7/D8）同源同因。**

**备注**：vools 侧对 D5/D7/D8 **一律不吸收**（不把 mbt 自造形态引入 vools，避免反向污染）；见 `test_vsql_conformance.py` 的 allowlist 归因。

