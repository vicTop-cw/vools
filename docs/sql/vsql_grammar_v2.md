# vsql 语法 v2（vools 实现面）

> 2026-12-03。真源 = **vsql-mbt**（`PLAN_DAG_MODES_20261201.md` + `docs/GRAMMAR_NOTES.md`）。
> 本仓（`vools.sql.vsql`）**只实现、不复制语法定义**；本文是**实现面速查 + 对齐裁定**，
> 与 mbt 的差异/裁定见文末「对齐裁定」。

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

## 四、静态 lint（`vools.sql.vsql.lint`）

纯分析、不执行。规则码对齐 vsql-mbt `analyze/lint.mbt` W7：

`E_ORDER_CONFLICT` / `W_UNCOVERED_DEP` / `E_SQL_DUP` / `E_LOOP_LIMIT` / `E_PARALLEL_VAR` / `E_SAVE_NO_WRITE` / `W_CHECK_LEGACY` / `W_UNKNOWN_ANNOTATION`。
`lint_with_severity(job, {"CODE": "error"|"warning"})` 覆盖级别；`render_lint_text` 出文本。
严重度可在 `project.yaml` 的 `lint:` 块配置。

## 五、工程级段序 DAG（`vools.sql.vsql.project`）

`build_project(root, dialect=None) -> DagGraph`：扫 `project.yaml` + `**/*.vsql`；边三源 = order（同文件段序）+ `--@after`；**传递冗余消除**取直接前驱（字典序）。节点键 `<file>#<idx>`；`W_AFTER_REDUNDANT` / `W_AFTER_PRUNED`；错误 `E_AFTER_UNKNOWN` / `E_AFTER_SEG` / `E_CYCLE`。`render_dag_text` 出确定性文本（工程金样口径）。`lift_dag` 做 `--only` 子集提升。

**表名识别**：`deps_of` / `writes_of` 支持**反引号**标识符（如 `` `dwh`.`qt1` `` → `dwh.qt1`，剥壳，对齐 vsql-mbt `deps.mbt::strip_backticks`）；`strip_sql_noise` **不把反引号当字符串引号**。

**序数展开**（`expand_ordinals`，方言无关）：`GROUP BY` / `ORDER BY` 的数字序数展开为 SELECT 表达式本体（去别名）；多语句按**顶层 `;`** 逐条处理（不跨语句串味）；`select *` 的序数**不展开**（`group by *` 非法）；解析不确定时原样返回。

## 六、plan.json（v1，只追加）

`job_to_plan` 产出；**v1 只追加、不删除/改名**。追加键：`vars.dialect/run_form`、段级 `kind="block"` + `transforms`/`sinks`/`dialect`/`after`、`loops.mode`（字面量 ≤100 → `static`）。旧 plan（缺新键）仍可 `plan_to_job` 装载。详见 `vools/sql/vsql/plan_schema.md`。

## 七、对齐裁定（2026-12-03）

| 分歧 | 裁定 |
|---|---|
| D1 `@var`/块收尾 | 规范 = `--@var { 条目(必带 `;`) --}` + `--}` 收尾（三方交集）；宽容项不追平 |
| D3 未知注解 | 对齐 mbt **透传** + lint `W_UNKNOWN_ANNOTATION` |
| D4 `{{a${dt}}}` 混合嵌套 | **已修（vools 侧）**：花括号含 `$` 保字面 + 内部 `${X}` 照换；对齐 mbt 按 `$` 切块 |
| D5 `@loop` 语法 | canonical = **paren**（Clip+vools+mbt 文档一致）；mbt 实现/金样为漂移，动作在 mbt |
| D6 输出契约 | mbt 的 `.sql`/`.deps.txt`/`.plan.json` 与 vools 的 `emit_sql`/`deps`/`job_to_plan` 是**两套契约**；S17 收敛为「可解析率 + 工程 DAG 对拍」 |

**跨实现落点**：语料对拍见 `vools/tests/sql/test_vsql_project_dag.py`（工程 DAG，逐字节）与 `test_vsql_conformance.py`（语料可解析率门禁）。
