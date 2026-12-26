# plan.json schema v1（vools.sql.vsql IR 序列化）

状态：**定案（v1，字段写死）**，2026-11-24，W2（计划 §3-W2 / §7）。
用途：12 月 MoonBit 版 `vsql-mbt` 消费同一份 plan.json 并 emit 等价 SQL；
两侧由同一批 golden case 校验（`vools/sql/vsql/tests/golden/*.json`，届时补齐）。

## 定位与不变量

- plan.json 是**编译期 IR**：只含编译期可确定的注解与 SQL 原文。
- SQL 文本（segment.text / var.value）保留 `$X` / `${X}` 占位符**原文**，
  不烘焙运行时取值（`@run` 取数、表达式求值、`<~` 文件读入都是运行期行为）。
- 变量求值、`@loop` 展开、渲染由各侧**运行时**完成；emit 等价性以
  round-trip（A2.5）为基线：`compile_text -> job_to_plan -> plan_to_job`
  后 `emit_sql` 与原 Job 逐字一致。
- 字段一旦发布不得改名/删除；新增字段只能追加，读取方必须忽略未知字段
  （向前兼容）；破坏性变更升 version。

## 顶层对象

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `version` | int | 是 | 恒为 `1`（v1） |
| `src` | string | 是 | 源 .vsql 路径（`<text>` 表示来自内存文本） |
| `base_dir` | string | 否 | `<~` 相对路径的解析基准目录（空串表示未定） |
| `source` | string | 否 | **v1 追加字段**：模板原文；`parallel.run_key` 批次键需要。旧 plan 缺省时按空串装载 |
| `vars` | array\<VarDef\> | 是 | 变量定义（按源文件出现顺序） |
| `nodes` | array\<Node\> | 是 | 语句树（保持源文件顺序与嵌套） |

## VarDef 对象

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `name` | string | 是 | 变量名 `[A-Za-z_]\w*` |
| `kind` | string | 是 | `str` / `file` / `expr` / `run` / `run_file` |
| `value` | string | 是 | 字面量 / 相对或绝对路径 / 表达式 / SQL 文本（占位符原文保留） |
| `line` | int | 是 | 源文件行号（1 起） |
| `pg` | bool | 是 | `@run_pg`（走 vPg）标记 |
| `expr` | bool | 是 | `@run` 的 SQL 是否为表达式（需 eval） |
| `mapping` | object | 否 | `<~` 文件变量的占位符映射 `{名字: 替换文本}`。**2026-11-30 追加可选键**：缺字段 = 无映射（旧 plan 兼容）；值均为 string |

## Node 对象（kind 判别）

### segment

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `kind` | string | 是 | 恒为 `"segment"` |
| `name` | string\|null | 是 | `@sql` 段名；未命名为 `null` |
| `line` | int | 是 | 段起始行号 |
| `text` | string | 是 | SQL 原文（注释保留；占位符原文保留） |
| `check` | bool | 是 | 是否带 `@check`（含 `--@depgate` / `--@resgate` 别名注解） |
| `check_mode` | string\|null | 是 | `meta` / `result` / `assert` / `tb` / null。**2026-11-29 vsql 对齐追加 `result`**；`meta` 即 depgate（依赖闸门，`--@depgate` 等价 `--@check`） |
| `check_opts` | object | 是 | `@check` 参数字典（`need`/`expect`/`skip`/`wait`/`rule`/`tb`/...；值均为 string/bool/嵌套 string 字典）。**2026-11-29 追加可选键**：`min`（int，resgate 最小行数）、`max`（int，resgate 最大行数）、`result`（bool，depgate 放行后是否做结果核验，false=off） |
| `save` | [string, string]\|null | 是 | `["dir"|"file", target]`；未声明为 `null` |
| `loops` | array\<[string, string]\> | 是 | 外层 `@loop` 的 `[loop名, 循环变量]` 链（由内到外的源文件顺序） |

### loop

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `kind` | string | 是 | 恒为 `"loop"` |
| `name` | string | 是 | 循环名（匿名时为解析器生成的 `loopN`） |
| `var` | string | 是 | 循环变量名 |
| `sep` | string | 是 | 分隔符（默认 `","`） |
| `line` | int | 是 | `@loop` 行号 |
| `parallel_work_id` | string\|null | 否 | **v1 追加字段**：并行声明。`null`=串行；`""`=运行期决定 engine；非空=固定 engine 标识。旧 plan 缺省时按 `null`（串行）装载 |
| `body` | array\<Node\> | 是 | 循环体节点（可为 segment / 嵌套保留字段，v1 不允许嵌套 loop） |

## 语义约束（两侧共同遵守）

1. `vars[].name` 不得重复；`segment.name` 不得重复。
2. `loop` 体内 `@save file` 的 target 必须含循环变量引用（`$X`/`${X}`/`{X}`）。
3. `@loop` 展开次数上限 100（运行时行为，双方一致）。
4. emit 等价性：对同一份 plan.json 与同一组注入（vDF/get_modify_times/
   formatter/run_date），两侧 `emit_sql` 输出逐字一致。
5. 未知 `kind` / 缺 `kind` / `version != 1` 一律拒绝并报错（fail-closed）。

## v1 追加字段（2026-12-02，对齐 vsql-mbt **v2**）

> 来源：`../vsql-mbt/PLAN_DAG_MODES_20261201.md` + `PLAN_SYNC_SINK_TRANSFORM_DIALECT_20261202.md`；
> 本仓增量计划：`../../docs/PLAN_vsql_align_mbt_v2_20261202.md`（P2）。**仍为 v1，只追加不改名**。

| 位置 | 键 | 类型 | 说明 |
|---|---|---|---|
| `vars[]` | `dialect` | string | `@run` 家族方言：`sqlite` / `pg` / `mysql` / `oracle` / `spark`；`""` = 配置默认（裸 `@run`）。旧键 `pg` 保留（等价 `dialect=="pg"`） |
| `vars[]` | `run_form` | string | `@run` 取值形态：`sql`（`<-`）/ `file`（`<~`）；非 run 变量为 `""` |
| `nodes[]`（段） | `kind` | string | 现为 `"segment"` \| `"block"`：`@block NAME { … --}` 的原子段为 `"block"`（回读为 `Segment` + `is_block=True`） |
| `nodes[]`（段） | `transforms` | array\<string\> | `--@transform` 声明（按顺序，原文）；无则 `[]` |
| `nodes[]`（段） | `sinks` | array\<string\> | `--@sink` 声明（按顺序，原文）；无则 `[]` |
| `nodes[]`（段） | `dialect` | string\|null | `--@dialect` 归一后的名字（如 `postgres`→`pg`）；未声明为 `null` |
| `nodes[]`（段） | `render` | string\|null | **2026-12-18 追加**：`--@render` 归一后的声明（`auto` / `none` / `vars=a,b`）；未声明为 `null` |
| `nodes[]`（段） | `after` | array\<{file,segs}\> | `--@after` 文件级依赖；`segs=[]` 表示整个文件；未声明为 `[]` |
| `nodes[]`（loop） | `mode` | string\|null | 展开策略：`static`（变量值为字面量且按 `sep` 拆分 ≤100）\| `dynamic`（其它）；`None` = 未标注 |
| —— | `lineage` | —— | **预留（暂不产出）**：血缘辅助 `reads/writes`，待 vsql-mbt T0r7 定稿后追加 |

**兼容规则**：以上全部为**可选新增**；旧 plan（不含这些键）仍可 `plan_to_job` 装载（缺省 `[]` / `null` / `""`）。
读取方必须忽略未知键；`version` 保持 `1`。

## v1 兼容规则（2026-11-29 vsql 对齐，resgate/depgate）

- `check_mode` 新枚举值 `result`、`check_opts` 新键 `min` / `max` / `result`
  均为**可选新增**：旧 plan 不含这些键时按原语义装载（meta 模式无结果核验）；
  新 plan 含这些键时序列化/反序列化必须**原样保留**（不做白名单裁剪）。
- 读取方必须忽略未知键（向前兼容）；**不升 version，仍为 `1`**。

## §7 工程级扁平契约换轨（2026-12-03，裁决 B / T0.5.1）

> 真源：`../vsql-mbt/SYNTAX/vsql_syntax.md` §7；定案计划：
> `../../workbuddy/plan/PLAN_vsql_syntax_truth_20261203.md` §3-P4。**仍为
> version=1**（换轨非升版）。产出侧完全重写；读取侧双轨兼容旧 v1。

**产出侧 `job_to_plan` 顶层字段集**（`version` 恒 `1`）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `version` | int | 恒 `1` |
| `template` | string | 模板原文（替代旧 `source`；`parallel.run_key` 批次键） |
| `vars` | array | 变量定义（`name/kind/value/line` + `dialect/run_form/pg/expr/mapping`） |
| `loops` | array | paren 款 `{name,var,sep,line,end_line,mode,parent,...}`；range 款（mbt 私有）`{name,start,end,...}` |
| `checks` | array | `{key,name,mode,opts,line}` |
| `statements` | array | `{line,deps[],partitions[],full_table_scan,text,key}`（mbt 契约） |
| `saves` | array | `{key,mode,target,line}`（堆叠逐条） |
| `segments` | array | `{key,transforms,sinks,dialect,render,...}`；`key` 为真源 §5.3 命名 `{名}` / `{名}__N`（无名 loop `loopN__N`）；`render` 为 `--@render` 声明（旧 plan 缺省 `null`） |

**加性键**（模板路径/根、顶层 `--@dep`、loop 父链与顺序）：`template_path` /
`template_root` / `deps` / `loops[].parent` / `loops[].order`。按 §7「读取方
忽略未知键」消费，不改变真源字段语义。

**换轨删除键**：产出侧不再写 `src` / `base_dir` / `source` / `nodes[]`；
它们仅保留在**读取侧旧 v1 兼容路径**（`plan_to_job` 见 `src/nodes` 时走
旧解析）。

**读取侧 `plan_to_job` 双轨**：

- 新扁平契约：顶层含 `segments` + `template` → `_flat_job_from_plan`（含
  loop 组树重建、`saves` 按 `key` 回填、`includes`/`after`/`dialect` 还原）；
- 旧 v1：含 `src`/`vars`/`nodes` → `_nodes_from_plan`（零回归）；
- `version != 1` 一律 `PlanError`（fail-closed）。

**判据（R3 修正）**：产出字段集与 §7 逐项对照（self-consistency）+ 圆往返
`compile_text → job_to_plan → plan_to_job` 的 `emit_sql` 逐字一致；mbt golden
逐字段对拍按可达性 ratchet 放 P5，不作本切片硬判据。

对应测试：`test_vsql_plan_flat_contract.py`（新增）、`test_plan.py`（圆往返）、
`test_vsql_project_dag.py`（§5.3 语义键 + §5.5 loop 组边）。

### 下游逐处适配清单（裁决 B：不得静默失效）

| 消费点 | 改动 | 零回归证据 |
|---|---|---|
| `plan.py::plan_to_job` | 双轨：新 `segments+template` → `_flat_job_from_plan`；旧 `src/nodes` → `_nodes_from_plan`；旧键 `pg`/`run_file` 归一为 `dialect`/`run_form`（仅 run 家族），普通变量不被误标 | `test_vsql_plan_roundtrip.py` 旧 v1 fixture + pg/run_file 兼容 + version≠1 拒绝 |
| `parser.py::Job.template` | 新增 `template` 属性别名 `source`（两者同源）；`run_key` 改取 `self.template` | `test_emitter.py::test_run_key_stable_across_flat_plan_roundtrip` |
| `parallel.py` | 无 plan 结构依赖：经 `job.run_key(ctx)` / `job.path` / `job.eval_vars` 消费，随 `Job.template` 适配自动生效 | `test_vsql.py::test_parallel_groups_and_run_key` + round-trip 批次键一致 |
| `emitter.py` | 无 plan 结构依赖：仅消费 SQL 文本/`statement_to_ir`，不读 `nodes[]`，故换轨不影响 | `test_emitter.py` 四方言（spark/postgres/oracle/sqlite）逐字一致 + 序数展开 |

**读取侧旧键归一规则**（`_var_def_from_rec`）：
- `pg=true` 且未给 `dialect`、且 `kind ∈ {run, run_file}` → `dialect="pg"`；
- `run_file=true` 且 `kind=file` → `kind="run_file"`、`run_form="file"`；
- 未知键一律忽略（§7），`version != 1` 一律 `PlanError`。
