# vsql 语法 v2（vools 实现面）

> 2026-12-03。**语法唯一真源 = `E:/IDEProjects/AI/vsql-mbt/SYNTAX/vsql_syntax.md`**
> （12-03 15:01 定稿）；本文所有语法判定一律引 SYNTAX 条款号（§1–§8），
> **不复制语法定义**。本仓（`vools.sql.vsql`）只实现、不复制；本文是
> **实现面速查 + 对齐裁定**，与真源的差异/裁定见文末「对齐裁定」与
> `fist-mbt/reports/2026-12-03-vsql-syntax-deviations.md`。

## 一、注解清单

| 注解 | 形态 | 说明 |
|---|---|---|
| `--@var` | 块式 `--@var { A <- 'x' ; … --}`（**条目分隔 `;` 可省**）；**legacy 行式** `--@var A 'x'`（deprecated） | 文件内至多一个、置顶；`<-` 字面量/表达式、`<~` 文件（+KEY 映射）、`@run` 家族 |
| `--@loop` | `--@loop 名(VAR[, 'sep']) [parallel_work_id="…"] { … --}` | 遍历变量值的 `sep` 拆分；不支持嵌套；`sep` 缺省 `,`；**行尾参数 fail-closed**（未知 / 漏引号参数报错，不被静默丢弃） |
| `--@block` | `--@block 名 { … --}` | 多语句合并单节点；不嵌套、体内禁 `@loop` |
| `--@sql` | `--@sql 名` | 段命名（文件内唯一） |
| `--@save` | `--@save dir:'目录'` / `--@save 'x.sql'` | 渲染后 SQL 落盘 |
| `--@after` | `--@after file` / `file#N` / `file#[1,3]` / `file#段名` | 工程级依赖（**只认 `--@after`**，血缘不建边）；可堆叠去重 |
| `--@transform` / `--@sink` / `--@dialect` | 段修饰 | 只结构化与校验；不导入函数、不连库、不写文件 |
| `--@render` | `--@render auto` / `none` / `vars=a,b` | 段级渲染闸（对齐 Clip 2026-12-15）：`none` 禁止段内存在引用；`vars` 必须与实际引用一致；`auto` 为默认 |
| `--@run` 家族 | `--@run` / `--@run_sqlite|pg|mysql|oracle|spark`（`<-` / `<~`） | 走配置方言；缺省 sqlite |
| `--@check` / `--@depgate` / `--@resgate` | 见 [vsql_check_modes.md](vsql_check_modes.md) | 检查站（depgate / resgate / assert / tb / **legacy**） |

**未知注解**：`--@x`（含历史 `--@etl`）**原样透传**（并入段正文）；笔误由 lint `W_UNKNOWN_ANNOTATION` 点名（对齐 mbt）。

## 二、块终结符

统一 **`--}`**（行尾判定，支持内联）；`@var` / `@loop` / `@block` 三处共用。
裸 `}` 为**兼容宽容**（vools/mbt 接受，Clip 不接受）；`--@endloop` 为 mbt 兼容形态。
**规范形态（三方交集）= `--}`**。

## 三、占位符与转义（escape-wins）

- 形态：`${X}` / `$X` / `{X}`。
- 转义：`$${X}` → 字面 `${X}`；`$$` → 字面 `$`；`{{X}}` → 字面 `{X}`（**成对**才转义，未配对 `{{`/孤立 `}}` 保持字面量）；`{{…$…}}`（含 `$`）→ 花括号**保字面** `{{…}}`、其内 `${X}` 照常替换（对齐 mbt 按 `$` 切块：`{{a${dt}}}`→`{{a2026-11-28}}`；内部**不带花括号**的 `$X` 保字面）。
- 渲染闸：段可声明 `--@render none|vars=a,b|auto`；渲染前对照 `render_sites` 引用清单，渲染后校验数字量词、转义字面量和引号型 Map/JSON 不丢失；严格模式禁止残留模板引用。`emit_plan` 每段输出 `[render] file=… seg=… line=… vars=… literals=…`，供执行前定位。

## 四、静态 lint（`vools.sql.vsql.lint`）

纯分析、不执行。规则码对齐 **SYNTAX §6 的 24 码表**（error + warning 各 12）：
`E_ORDER_CONFLICT` / `W_UNCOVERED_DEP` / `E_SQL_DUP` / `E_LOOP_LIMIT` / `E_PARALLEL_VAR` / `E_SAVE_NO_WRITE` / `E_SAVE_LOOP_FIXED` / `W_CHECK_LEGACY` / `W_UNKNOWN_ANNOTATION` / `W_VAR_UNBOUND`（§3）/ `E_DIALECT_*` / 其余见 `test_vsql_lint_codes.py`。
parser 硬错（结构/语法）保持解析期拒绝；lint 只出 finding，不替代解析。
`lint_with_severity(job, {"CODE": "error"|"warning"})` 覆盖级别；`render_lint_text` 出文本。
严重度可在 `project.yaml` 的 `lint:` 块配置（经 `DagGraph.lint_severity` 生产调用链）。

## 五、工程级段序 DAG（`vools.sql.vsql.project`）

真源 SYNTAX §5.3/§5.5。`build_project(root, dialect=None) -> DagGraph`：扫 `project.yaml` + `**/*.vsql`；边三源 = order（同文件段序）+ **loop 组边**（`group`，迭代扇出/汇聚，加性元数据、`dag_to_dict` 可见，不参与传递归约）+ `--@after`；**传递冗余消除**取直接前驱（字典序）；血缘不建边（§5.4）。

**节点键双轨**（§5.3）：稳定键 `<file>#<idx>` 保留供旧 plan 读取路径与金样对拍；真源语义键 `DagNode.semantic_key` = `{名}` / `{名}__N`（无名 loop `loopN__N`），与 `plan.py` 段键一致。`W_AFTER_REDUNDANT` / `W_AFTER_PRUNED`；错误 `E_AFTER_UNKNOWN` / `E_AFTER_SEG` / `E_CYCLE`。`render_dag_text` 只看稳定键 + deps，确定性文本（工程金样口径，零漂移）。`lift_dag` 做 `--only` 子集提升。

**表名识别**：`deps_of` / `writes_of` 支持**反引号**标识符（如 `` `dwh`.`qt1` `` → `dwh.qt1`，剥壳，对齐 vsql-mbt `deps.mbt::strip_backticks`）；`strip_sql_noise` **不把反引号当字符串引号**。

**序数展开**（`expand_ordinals`，方言无关）：`GROUP BY` / `ORDER BY` 的数字序数展开为 SELECT 表达式本体（去别名）；多语句按**顶层 `;`** 逐条处理（不跨语句串味）；`select *` 的序数**不展开**（`group by *` 非法）；解析不确定时原样返回。

## 六、plan.json（SYNTAX §7 工程级扁平契约，version 恒 1）

真源 SYNTAX §7；裁决 B（产出侧完全换轨、读取侧双轨兼容旧 v1）。`job_to_plan` 产出顶层 `version` / `template` / `vars` / `loops` / `checks` / `statements` / `saves` / `segments`；**不再产出** `src`/`base_dir`/`source`/`nodes[]`（仅旧 plan 读取路径认）。加性键 `template_path`/`template_root`/`deps`/`loops[].parent`/`loops[].order` 按 §7「忽略未知键」消费。

`segments[].key` 用 §5.3 真源命名 `{名}` / `{名}__N`（无名 loop `loopN__N`）；`statements[]` 带 `line`/`deps`/`partitions`/`full_table_scan`/`text`。旧 plan 的 `pg`/`run_file` 键读取归一（run 家族 → `dialect`/`run_form`）；`version != 1` 报 `PlanError`。下游 `Job.template`（别名 `source`）供 `run_key` 同源消费。详见 `vools/sql/vsql/plan_schema.md`。

## 七、对齐裁定（2026-12-03）

| 分歧 | 裁定 |
|---|---|
| D1 `@var`/块收尾 | 规范 = `--@var { 条目(必带 `;`) --}` + `--}` 收尾（三方交集）；宽容项不追平 |
| D3 未知注解 | 对齐 mbt **透传** + lint `W_UNKNOWN_ANNOTATION` |
| D4 `{{a${dt}}}` 混合嵌套 | **已修（vools 侧）**：花括号含 `$` 保字面 + 内部 `${X}` 照换；对齐 mbt 按 `$` 切块 |
| D5 `@loop` 语法 | canonical = **paren**（Clip+vools+mbt 文档一致）；mbt 实现/金样为漂移，动作在 mbt |
| D6 输出契约 | mbt 的 `.sql`/`.deps.txt`/`.plan.json` 与 vools 的 `emit_sql`/`deps`/`job_to_plan` 是**两套契约**；S17 收敛为「可解析率 + 工程 DAG 对拍」；plan.json 逐字段对拍按可达性 ratchet（T0.6.1） |
| B plan 契约 | 裁决 B：产出侧换轨 SYNTAX §7 扁平契约，读取侧双轨兼容旧 v1（见 §六 / `plan_schema.md`） |
| D7/D8 已吸收 | @save 裸路径/堆叠（§4.7）+ @include 片段内联（§4.6）本轮补齐；conformance allowlist 从 16 → 9，可解析率 65/80 → 72/81（ratchet） |

**跨实现落点**：语料对拍见 `vools/tests/sql/test_vsql_project_dag.py`（工程 DAG，逐字节）与
`vools/tests/sql/test_vsql_conformance.py`（语料可解析率门禁 72/81 + project DAG 对拍）。
语法定义以 SYNTAX §1–§7 为唯一判据；本仓偏差登记见
`fist-mbt/reports/2026-12-03-vsql-syntax-deviations.md`。
