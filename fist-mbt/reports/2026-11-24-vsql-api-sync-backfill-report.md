# vsql API 同步 + 通用回溯执行器（G1-G7）实施报告

- 日期：2026-11-24
- 计划：fist-mbt/plan/draft/2026-11-24-vsql-api-sync-backfill.md（开关全启用：P0s=G1-G6 + P1s=G7）
- 真源（只读，未动）：D:\work\Clip\Jump\common\vsql.py（今日 18:16 版）/ vsql_runtime.py（今日 17:46 版）
- 落点：vools/sql/vsql/{parser,runtime,parallel}.py 修改、新增 vools/sql/backfill.py、tests/sql/ 配套用例

## 一、结果摘要

G1-G7 全部落地，逐条对齐真源语义：

| 项 | 落点 | 内容 |
|---|---|---|
| G1 | parser.py `VarDef` / `_parse_var_line` | `<~` 文件变量支持 `KEY="替换文本"` 映射：KEY 可为标识符（替换 `{KEY}`/`${KEY}`）或带引号 token（整段替换，如 `'{start_ds}'`）；路径闭合引号扫描支持反斜杠转义（真源 L376-391 同款） |
| G2 | parser.py `Job.__init__` / `eval_vars` / `_do_render` | 方案A延迟渲染：普通 `<~` 文件变量原文入 ctx 并登记 `_lazy`，段渲染时先注入正文再统一 render 一次——文件内 `${VAR}` 可见 @loop 当前迭代值；`run_file` 仍 bind 期立即渲染 |
| G3 | parser.py `iterate` | @loop 展开双上限：串行 100 / `parallel_work_id is not None`（含 `""`）5000 |
| G4 | runtime.py `_mask_escapes` / `render` | 字面花括号 `{{`→`{`、`}}`→`}` 掩码（\x00LBR/RBR 占位），与既有 `$$X`/`$${X}`/`$$` 系共存，format 后按序还原 |
| G5 | 新增 vools/sql/backfill.py | 通用回溯执行器（泛化自 Clip 临时脚本 run_backfill_label_1124.py）：`day_list` 闭区间逐日；`run_backfill(tpl, from_day, to_day, ...)` 有 psycopg2 走 `run_parallel`（`ctx=` 传参），无 psycopg2 降级 `_run_seq` 顺序分片（`WORKER_INDEX`/`TOTAL_WORKERS`，`groups[idx::total]`）；分组失败聚合 stderr 明细并收尾 `RuntimeError`（禁 sys.exit）；print 走 stderr；`main()` CLI（--from-day/--to-day/--engine-id/--loop-var/--poll/--stale-min/--dry-run） |
| G6 | parallel.py `run_parallel(ctx=)`（既有） | 形参已在；测试以 FakeQ + ctx 路径验证 mapping 模板随迭代渲染 |
| G7 | parallel.py `TaskQueue.export_csv` | 批次监控 CSV 导出：summary（state,count）+ failures 全量明细；utf-8-sig 带 BOM（Excel 可直接打开）；返回失败行数 |

Linkis 兼容约定（禁 sys.exit、错误 raise RuntimeError、print 走 stderr）与 Python 3.6 兼容（全 %-format，无 f-string）均满足；`mapping`/`_lazy` 保持内部、未加入 `__all__`。

## 二、验证证据

1. 新增 `tests/sql/test_vsql_api_sync_g1_g7.py`（18 用例）+ `tests/sql/__init__.py`：
   - `python -m pytest tests/sql/ -q` → **97 passed, 0 failed**（含既有 5 个 sql builder 测试文件 79 用例，vools.sql 包整体无回归）。
2. 全仓回归 `python -m pytest tests/ -q`：完成，仅 3 个失败，隔离复跑确认均为预存/环境问题，与本次改动零交集（本次改动文件不在任何失败链路上）：
   - `tests/core/test_py36_syntax_guard.py`：actus/tests 两个既有文件含 BOM（U+FEFF）无法编译——预存；本次新增文件全部通过编译扫描；
   - `tests/test_sys_cmd.py::test_shell_not_found`（Windows shell 语义，预存）；
   - `tests/test_vconcurrent_subprocess_audit.py::test_string_without_shell_is_loud`（同上，预存）。
   - vools/sql 相关 0 失败。
3. 导入冒烟：`python -c "from vools.sql.backfill import day_list, run_backfill, _run_seq, main; ..."` OK；`import vools`（0.9.0）OK。
4. 验收对照（计划 §三）：
   - G4 `{{run_date}}` 字面保留：`test_double_braces_kept_literal_dollar_replaced`（`select '{{run_date}}' as a, '${run_date}' as b;` → `select '{run_date}' as a, '20260102' as b;`）+ `test_end_to_end_emit_sql`（{{ }} / ${X} / $${X} 三形态共存）✓
   - G3 双上限：串行 101 报「超过 100 上限」/ 串行 100 OK / 并行 101 OK / 并行 5001 报「超过 5000 上限」✓
   - G5 降级分片：mock `parallel._psycopg2=None`（运行期读取）+ 环境变量 2 分片断言 worker 1 只跑 groups[1::2]（20260102/20260104）；WORKER_INDEX 越界 RuntimeError；`${nope}` 缺失 → 4 分组失败 → RuntimeError「backfill 完成但有 4 个分组失败」✓
   - G6 `ctx=` + mapping：FakeQ 内存 TaskQueue（claim 6 元组协议对齐）+ `job.eval_vars(rt)` 后 `ctx.put(loop_var, days)` → `run_parallel(ctx=ctx)`；断言映射值内 `${run_date}` 拿到当前迭代（date_format(date_sub('2026010x',1),...)）且文件内 `{{keep}}` 保留字面 ✓
   - G1 映射解析：标识符 KEY + 带引号 token KEY 双例；坏映射（K=v）与未闭合路径 ParseError ✓
   - G2 延迟渲染：文件内 `${d}` 拿 @loop 迭代值（`v1,v2` 整串不再出现）、`_lazy` 登记、带引号 token 整段替换 ✓
   - G7 export_csv：FakePG 路由 summary/failures 双查询；CSV 表头与内容（含多行错误详情）断言 ✓

## 三、资源消耗

- 代码：修改 3 个既有文件（parser.py / runtime.py / parallel.py 局部段落），新建 2 文件（backfill.py 158 行、测试 377 行 + 空 __init__.py）。
- 执行：tests/sql 快速反馈 4 轮、全仓 pytest 1 轮、隔离复跑 1 轮、收集统计 1 轮；导入冒烟 1 次。
- 终审：code_review deep 一轮，12 发现（P2×5 / P3×7，去重后有效项见下）。

## 四、遗留风险

1. 【真源继承边界】`_do_render` 惰性注入正则（真源 vsql.py L656 同款）在段文本出现 `$$文件变量` / `$${文件变量}` 时会命中转义引用的内层 `$VAR`，`$$` 转义被拆开——真源同行为。终审 P2 建议加 `(?<!\$)` 负向断言，但会偏离真源；按 API 同步口径不改，真源修复时跟进。
2. 【真源继承边界】`{FILEVAR}` 裸花括号引用不经延迟注入（render 兜底 formatter 直接用 ctx 原文替换，文件内残留 `${VAR}` 不再渲染）——真源同行为；建议现场模板统一用 `$VAR`/`${VAR}` 引用文件变量。
3. 【真源继承边界】`<~` 路径以单个 `\` 紧邻闭合引号（如 `'C:\tools\'`）报「缺少闭合单引号」——真源同行为；Windows 路径请写 `\\` 转义或改用 `/`。
4. 【契约文档滞后】vools/sql/vsql/plan_schema.md §语义约束 item 3 仍写「@loop 展开上限 100」，未更新为串行 100 / 并行 5000 双上限（终审 P3）。该文件不在本次允许改动清单（parser/runtime/parallel/__init__ + backfill + tests）内，未动，建议下批同步。
5. 【功能可达性】`export_csv` 目前仅编程式 API，无 CLI 子命令（parallel.py main 白名单仍为 run/tasks/reset）——G7 计划定义即方法级；现场若需命令行导出，后续可加 `export` 子命令（终审 P3 建议）。
6. 【测试环境预存失败】全仓 3 个预存失败与本任务无关（见验证证据 2），不阻塞本计划。

## 五、超额内容

- 无超额代码改动。终审采纳的唯一代码修正是 G7 新代码内部完善：CSV 写出 `utf-8` → `utf-8-sig`（带 BOM），兑现 docstring「Excel 可直接打开」承诺（终审 P3，双条重复发现）。
- 未触碰 W1 pack、W3 vkit、W4 tb_meta、W6 json_udfs、V1-V13、Clip 侧任何文件；真源目录只读。

## 六、来源

- 计划：fist-mbt/plan/draft/2026-11-24-vsql-api-sync-backfill.md
- 真源（只读）：D:\work\Clip\Jump\common\vsql.py（18:16）/ vsql_runtime.py（17:46）；只读副本 fist-mbt/tmp/truth/
- G5 原型参考：D:\work\Clip\202611\20261124\run_backfill_label_1124.py（只读副本 fist-mbt/tmp/truth/）
- 终审：code_review deep（12 发现；其中「无测试」为误报——tests/sql/ 既有 79 用例 + 新增 18 用例全绿；采纳 utf-8-sig 1 项；其余为真源继承语义或范围外文档同步，已入遗留风险）
- 验证记录：pytest tests/sql 97 passed；全仓 pytest 3 预存失败（隔离复跑确认）；导入冒烟通过
