# vools vsql 全模块代码审查报告（2026-11-30）

- 审查范围：`vools/sql/vsql/` 全部 8 个源文件（parser / runtime / parallel / emitter / ordinals / plan / errors / __init__）+ `vools/sql/backfill.py` + 相关测试
- 方法：4 个子代理并行分模块精读（约 3000 行）→ 主审逐条真实执行复核 → 定级 → 最小修复 → 回归固化 → 全量门禁
- 结论：**确认并修复 12 个 bug（3🔴 / 9🟡）；排除 10+ 项误报或设计意图；全量门禁 337 passed / 0 failed，无回归**

---

## 1. 总体印象

vsql 子系统整体质量较高：词法/渲染流水线（`$` 转义掩码 + 缺失变量聚合）、`TaskQueue.claim()` 的原子抢任务、方言能力声明式建模、plan v1 兼容规则，都是边界考虑周全的设计。本轮问题的共同特征是**"搬迁自 Clip 时丢片段"**与**"两条路径口径不一致"**：

- 🔴 三处都是"静默错误结果"——日期渲染错位、序列化后 emit 崩溃、ORDER BY 被注释吞掉，均不改变测试绿灯但污染生产数据；
- 🟡 多处是 vools 相对 Clip 真源（`fist-mbt/tmp/truth/`）的**未登记回归**（run_date / _looks_pg / 静态分区），以及模块内部两侧口径不一致（注入侧 vs 切分侧、解析 vs 消费、IR 路径 vs 文本路径）。

修复一律采用最小改动，优先对齐 Clip 真源逐字实现；涉及契约冲突（如未知方言）时按项目既有 fail-fast 口径统一，而非引入新行为。

---

## 2. 修复清单（12 项）

### 🔴 Blocker

| # | 文件:行号 | 现象 | 根因 | 修复 |
|---|---|---|---|---|
| 1 | `runtime.py:808` formatter | `{run_date+1}` 渲染成今天±N 而非本次运行日，回溯/local emit 写错分区 | vools 搬迁丢失 Clip `vsql_runtime.py:770-771` 的 `kw["run_date"]=self.run_date` | 恢复注入（含 fallback 分支） |
| 2 | `plan.py:38,60` vars | `<~` 占位符映射 round-trip 后丢失，`emit_sql` 抛 `MissingVar`，run_key 漂移 | `job_to_plan` 只写 6 字段漏 `mapping` | v1 追加可选键 `mapping`；`plan_schema.md` 同步；旧 plan 兼容 |
| 3 | `ordinals.py:140,184` strip_alias | `select a -- as y ... group by 1 order by 2 desc` 展开后 ORDER BY 被吞进注释，结果集排序静默改变 | 扫描未跳过 `--`/`/* */` 注释；隐式别名正则又命中注释内的 y | 显式 as 扫描跳注释；隐式匹配前遮罩注释为等长空格 |

### 🟡 Suggestion

| # | 文件:行号 | 现象 | 修复 |
|---|---|---|---|
| 4 | `parser.py:482` `_parse_check` | `table=` 被接受但下游只读 `tb`，静默走成 depgate 分支 | `table` 归一化为 `tb` |
| 5 | `runtime.py:84,155` deps_of | `create table ... as select` 的输出表被当依赖，新建表任务误判未就绪 | 增 `_CREATE_TGT` 并加入 targets 排除集 |
| 6 | `emitter.py:109` `_emit_insert` | IR 节点路径 INSERT 不展开序数（Oracle 不可用），二次 emit 结果变化 | 对 `sel`/`cte` 调 `_emit_text`（幂等） |
| 7 | `parser.py:511` Job | 外部传 ctx（parallel 路径）时 `_lazy` 为空，文件变量循环占位符残留 | `Job.__init__` 从 var_defs 预计算 `_lazy` |
| 8 | `runtime.py:393,716` | `@run` 查裸 `vic_*` 表走 vDF（Hive）而非 vPg，生产卡住 | 恢复 Clip `_looks_pg` 自动路由 |
| 9 | `runtime.py:282,571` | 合法静态分区 insert `partition(ds='...')` 被误拒（且错误信息误写 create table） | 增 `_has_static_part`，insert 分支放行交 Spark 原生；create 仍拒绝 |
| 10 | `parallel.py:449` | 15 个任务全失败时返回 `failed=10`（`failures()` 默认 limit=10） | 失败数改取 `summary()["FAILED"]`；`failures()` 仅用于日志明细 |
| 11 | `parallel.py:246` reclaim_stale | 稳定打死 worker 的任务被无限回收，`pending_count` 永不归零，批次不收敛 | 回收计入 retry_count：未耗尽回 PENDING+1，耗尽置 FAILED |
| 12 | `emitter.py:202` emit_statement | 方言大小写敏感（`SPARK` 抛错），与 `supports_table_show` 口径不一 | 方言名 lower 化；未知方言仍 fail-fast（对齐 BUG-462），修正 docstring |

> 另：`ordinals.py` 带引号别名 `as "my col"` 一并纳入别名识别（并入 #3 修复），避免非法 GROUP BY。

---

## 3. 复核后判定「不修」的候选（记录不改动）

| 候选 | 判定 | 理由 |
|---|---|---|
| `is_retryable` 对完整 traceback 做子串匹配（`capacity` 等词误判） | 🟡 继承设计 | Clip 同源；属重试策略，改动面大且需真实 PG 错误码样本，贸然改风险高于收益 |
| `assert_value` 把 `0.0`/`"0.0"` 判通过 | 💭 边界 | 与 `0`/`False` 判定不一致但影响小 |
| `$$$X`/`$$${X}` 三段美元转义歧义 | 💭 边界 | Clip 同源歧义，改词法器风险高 |
| `run_key` 用 `\x00` 拼接的 NUL 碰撞 | 💭 罕见 | 需变量值含 NUL，SQL 模板场景不现实 |
| `groups()` 只合并相邻同 vals | 💭 设计 | 与 Clip 逐字一致；合并非相邻会改变执行顺序 |
| `@check assert` head 大小写敏感 | 💭 边界 | Clip 同源 |
| `--@resgate result=off` 语义矛盾未拦截 | 💭 边界 | 计划未定义该组合 |
| `#` 行内注释 / 单行 `@var` 含分号字符串 / `@loop` 尾随垃圾静默吞 | 💭 语法边界 | 均 Clip 同源；文档未承诺 `#` 注释支持 |
| Spark conf 异常时三开关不恢复 | 💭 环境 | 需 `spark.conf.get` 抛错，属特定环境边界 |
| `emit_statement(text, "mysql")` 抛异常 | 非 bug | 项目 BUG-462 明确未知方言 fail-fast；本次仅修大小写，docstring 已同步 |

---

## 4. 门禁验证

| 项目 | 结果 |
|---|---|
| 新增回归 `test_vsql_review_fixes_20261130.py` | **14 passed / 0 failed**（12 项修复 + 2 兼容用例） |
| 全量 `tests/sql` + `vools/tests/sql` | **337 passed / 0 failed / 0 errors / 1 skipped**（JUnit XML 统计，exit=0） |
| 1 skipped | Clip 真源缺席用例，封版报告已记载，非本轮引入 |
| 修复有效性 | 12 项逐一用真实执行复现验证（修复前 FAIL → 修复后 PASS） |
| Python 3.6 兼容 | 9 个改动文件全部通过 `.venv36` AST 解析（无 f-string/walrus/dataclasses） |
| 范围 diff 审计 | tracked 改动仅 vsql 子包 7 源文件 + plan_schema.md + 测试；无整仓格式化 |
| 工作区 | 测试副产物 `derby.log` 与临时文件已清理；无关 untracked 资产未触碰 |

---

## 5. 改动文件清单

| 文件 | 改动 |
|---|---|
| `vools/sql/vsql/runtime.py` | formatter 注入 run_date；`_looks_pg` 自动路由；`_has_static_part` 静态分区放行；`deps_of` 排除 create 目标 |
| `vools/sql/vsql/parser.py` | `table=`→`tb` 归一化；`_lazy` 编译期预计算 |
| `vools/sql/vsql/plan.py` | vars 序列化/反序列化追加 `mapping` |
| `vools/sql/vsql/plan_schema.md` | VarDef 表追加 `mapping` 可选键 |
| `vools/sql/vsql/ordinals.py` | `strip_alias` 注释跳过 + 隐式别名遮罩 + 引号别名识别 |
| `vools/sql/vsql/emitter.py` | `_emit_insert` 展开序数（幂等）；`emit_statement` 大小写不敏感 + docstring 对齐 |
| `vools/sql/vsql/parallel.py` | failed 计数取 summary；`reclaim_stale` 计入重试并收敛 |
| `vools/tests/sql/test_vsql_review_fixes_20261130.py` | 新增：14 例回归测试 |
| `tests/sql/test_vsql_api_sync_g1_g7.py` | 上一轮 backfill 修复的 3 例回归（本会话早前） |

---

## 6. 遗留与建议

1. `vools/sql/backfill.py` 与本轮新增测试文件均为 **untracked**，建议纳入版本跟踪避免丢失。
2. `is_retryable` 的 traceback 子串匹配是已知脆弱点，建议后续收集生产错误码样本后单独治理（需改重试策略，风险独立评估）。
3. 本轮未改动的 Clip 同源语法边界（`#` 注释等）如未来要支持，应作为**显式特性**同步 Clip 真源与文档，避免单边扩展造成对拍漂移。
