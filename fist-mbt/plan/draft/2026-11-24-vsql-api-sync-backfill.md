---
created_at: 2026-11-24
author: Trae 主会话（用户指令：探明 API 缺口 → 写计划 → atomcode 用 fist 实现，开关全部开启）
repo: E:\IDEProjects\AI\vools
truth_source: D:\work\Clip\Jump\common\vsql.py / vsql_runtime.py（只读真源，禁止修改）
status: 已定案，开关全部启用（P0s=true P1s=true）
---

# vsql API 同步 + 通用回溯执行器（G1–G7）

## 一、背景与缺口探明结论

vools.sql.vsql 于今日 11:00–15:01 移植自 Clip；之后 Clip 侧下午继续演进
（vsql.py 最后修改 18:16、vsql_runtime.py 17:46），共 7 处 API 缺口 = vools 落后量：

| # | 缺口 | Clip 真源（只读参考） | vools 现状 |
|---|------|----------------------|-----------|
| G1 | `<~` 文件变量映射：`VarDef` 增加 `mapping` dict；行语法 `MD <~ 'p.sql' '{start_ds}'="date_format(date_sub(...),'yyyyMMdd')"`，KEY 可为带引号 token（整段替换） | vsql.py `_parse_var_line` | parser.py `_VAR_DEF` 正则无 mapping 支持 |
| G2 | 延迟渲染：file 变量带 mapping 时 `eval_vars` 只做映射并标记 `_lazy`，不落值；`_do_render` 渲染正文前先把 `_lazy` 内容注入，再统一 render（循环变量此时在 child ctx 可用） | vsql.py `_do_render` | parser.py 无 `_lazy` 机制 |
| G3 | @loop 展开上限：串行 100 / `parallel_work_id` 非 None 时 5000 | vsql.py `iterate` | parser.py 硬编码 100（并行回溯 326 天会炸） |
| G4 | 字面花括号转义：`{{`→字面 `{`、`}}`→字面 `}`（LBR/RBR 掩码，render 末尾还原；与既有 `$$X/$${X}/$$` 共存） | vsql_runtime.py `_mask_escapes` | runtime.py `_mask_escapes` 只掩 $ 系，无花括号 |
| G5 | 通用回溯执行器 `vools/sql/backfill.py`：`run_backfill(tpl_path, from_day, to_day, engine_id, ctx=None, ...)` + `main()`；有 psycopg2 → `parallel.run_parallel`，无 → `_run_seq` 顺序分片（读 WORKER_INDEX/TOTAL_WORKERS 环境变量）；失败信息必须打印（Linkis 下 print 走 stderr，不用 sys.exit，raise RuntimeError） | Clip 临时脚本 run_backfill_label_1124.py（泛化） | 无 |
| G6 | 方案A × 并行回归：`run_parallel(ctx=...)` 路径下 lazy 映射变量渲染正确 | 今日 p3 实测通过 | 无对应测试 |
| G7 | TaskQueue 监控导出：`export_csv(run_key, path)` 导出 summary + failures 明细 | 今日靠 PG 直查 | parallel.py 只有 summary()/failures() |

## 二、工作项与开关（全部启用）

| 开关 | 工作项 | 状态 |
|------|--------|------|
| P0s | G1–G6 落地 vools.sql.vsql + 新增 vools/sql/backfill.py + pytest 用例 | ON |
| P1s | G7 export_csv + 测试 | ON |

明确不在本计划（另行处理，勿顺手做）：
- W1 `vools/data/pack.py`（目前 1 字节占位，另行派单）
- W3 vkit.py / W4 tb_meta.py / W6 json_udfs.py（toolchain 计划遗留）
- V1–V13 仓规范收编（另一计划 T0r46）
- Clip 侧任何文件（真源只读）

## 三、验收标准

1. pytest 全绿；新增用例至少覆盖：
   - G1 mapping 行解析（标识符 KEY 与带引号 token KEY 各 1 例）
   - G2 延迟渲染：含 mapping 的 file 变量在 @loop child ctx 内正确渲染
   - G3 串行 101 项报错 / parallel_work_id 模式 5001 项才报错
   - G4 `select '{{run_date}}' as a, '${run_date}' as b;` 渲染后 `{run_date}` 保留字面、run_date 被替换
   - G5 无 psycopg2 环境 `_run_seq` 分片逻辑（mock import 失败）
   - G6 run_parallel(ctx=) + mapping 模板断言
2. `python -c "from vools.sql.vsql.parser import ..."` 等新符号冒烟导入通过
3. 报告写入 `fist-mbt/reports/2026-11-24-vsql-api-sync-backfill-report.md`
   （结果摘要 / 验证证据 / 资源消耗 / 遗留风险 / 超额内容 / 来源）

## 四、边界与约定

- 只动 `vools/sql/vsql/*`、新增 `vools/sql/backfill.py`、对应 tests/
- 公开 API 命名对齐 Clip（`mapping`、`_lazy` 为内部实现，不进 __all__ 之外的新导出面）
- Linkis 兼容：禁 sys.exit；错误 raise RuntimeError；print 走 stderr
- 完成后按 FIST 机制终审 + 沉淀 memory/YYYY-MM-DD.md
