# vsql 对齐 Clip 2026-11-28 —— 封版归档报告（T0.6.2）

- namespace：`vsql-align-20261129`
- 计划：`docs/PLAN_vsql_align_clip_20261129.md`
- 真源：`D:/work/Clip/Jump/common/{vsql.py, vsql_runtime.py}`（2026-11-28 版，只读）
- 执行：fist-mbt-executor，2026-11-29
- 结论：**12 叶全部完成，§4 不变量 5/5，§6 验收清单 10/10 实测全绿，封版**

## 1. 提交清单（串行 R1 顺序）

| 叶 | 提交 | 内容 |
|---|---|---|
| T0.1.1 (S1) | `86d24b2` | parser `_parse_check`：min/max/result 三键 + head 分派 + 冲突校验扩展 |
| T0.1.2 (S2) | `a058309` | compile_text 接线 `--@depgate` / `--@resgate` |
| T0.2.1 (S3) | `f8221e1` | runtime depgate：`_depgate_one`（probe 缓存优先）+ cache key `(table, want_ds)` + 期望日统一 yyyymmdd |
| T0.2.2 (S4+S5) | `8ca3b15` | `result_check`/`_row_ok` + `run_statement(row_expect=)` 透传 + `_write_df_to_table` 行数回执与重复列名去重 |
| T0.3.1 (S6a) | `5c2d31f` | `_exec_one` need_result 三分支 + `row_expect` 构造 + `_res_check` |
| T0.3.2 (S6b) | `445f455` | `_meta_check` 日志面 depgate 前缀（判定语义不变） |
| T0.4.1 (S7) | `8bd53d0` | plan_schema.md v1 增补（result 枚举 + min/max/result 键 + 兼容规则） |
| T0.4.2 (S8) | `166e42e` | plan round-trip 入库用例 ×3（无白名单裁剪确认） |
| T0.5.1 (S9a) | `72a7042` | 解析/冲突单测 12 例 + INTENTIONAL_DIFFS（R2 路径等） |
| T0.5.2 (S9b+S10) | `911e94f` | 核验单测 + 4 plan golden + parser docstring 同步 + `docs/sql/vsql_check_modes.md` + Clip 对拍用例 |
| T0.6.1（门禁） | `c076b51` + `ecaba1a` | 裁决 A：mock 签名修复（4 处，语义零变更）+ INTENTIONAL_DIFFS 第 5 条 |
| T0.6.2（封版） | 本报告 | §5 风险落档 + §6 清单全勾附实测 |

工作资产（不入库）：truth 快照 `fist-mbt/tmp/truth/{vsql.py, vsql_runtime.py}` 已从 Clip 复取并加版本头（Clip 2026-11-28，R3 裁决）。

## 2. §5 风险与对策落档

1. **tb_meta.probe 非 Spark 环境不可用** → 已保留 `get_modify_times` 回退分支
   （`Runtime._depgate_one` ImportError → `_check_one`；单测用假 tb_meta
   monkeypatch `sys.modules`）。实测：`_smoke_s3_depgate.py` case9 +
   `test_t052_check_tables_*` 用例族。
2. **动态分区 overwrite 旧分区残留**（2026-11-28 生产踩过：整表 2×）→
   本计划未改变写入模式；告警已落 `docs/sql/vsql_check_modes.md`：
   **全历史重算表建议先 drop/truncate；显式 `result=off` 时也要确认分区覆盖范围**。
3. **row_expect 额外 count/limit 开销** → 默认只 `limit(1)` 非空检查；
   仅显式 `min`/`max`/`expect` 才精确 `count()`。实测：
   `_smoke_s45_resgate.py` s5.4（`row_expect={}` 不触发精确 count）。
4. **与 vsql-mbt 的 plan 字段命名漂移** → `plan_schema.md` 已同步
   （check_mode 增 `result` 枚举、check_opts 增 `min`/`max`/`result`、
   v1 兼容规则"可选键/原样保留/忽略未知键/不升 version"），供 vsql-mbt
   按其对齐计划消费。

## 3. §6 验收清单全勾（附实测证据）

- [x] `--@check` / `--@depgate` / `--@resgate` / `--@check result` / `result=off` 全部可解析
      —— `test_t051_*` 6 用例（`vools/tests/sql/test_vsql_check_align.py`）。
- [x] 依赖判定走 `tb_meta.probe(use_cache=True)`；重复检查同表只探一次
      —— probe 当日缓存优先（真源调用形态逐字一致：`selector/run_date/count/write`，
      缓存为 tb_meta 内部默认）；`test_t052_check_tables_cache_hit_and_stale_reprobe`
      断言 probe 参数；cache key `(table, want_ds)` 计数实证（`_smoke_s3_depgate.py`
      case7：同表同日 probe 恰 1 次；case8：跨日再探）。
- [x] 写入前 0 行可被阻断；`min/max/expect` 生效
      —— `test_t052_result_check_*`；`resgate 结果为 0 行，已阻断写入/继续`。
- [x] 重复列名 df 写入不报 ambiguous —— `test_t052_write_df_duplicate_cols_no_ambiguous`
      （`[a, NULL, NULL]` → `[a, NULL, NULL__d2]`，insertInto 按位置写）。
- [x] `plan.json` round-trip 保留新字段 —— `test_t042_*` ×3 + `test_t052_plan_golden_roundtrip`。
- [x] 旧 golden 全绿；新增 4 个 golden 全绿
      —— `vools/tests/sql` 120 passed 0 failed（108 既有 + 12 新增；其中
      4 golden parametrize 防漂移逐字比对 + 语义断言）。
- [x] `python -m pytest tests`（相关子集）通过
      —— `tests/sql` 200 passed 0 failed；`vools/tests/sql` 120 passed 0 failed。
      （红线处置：首轮 4 failed 系第四路资产 mock 停留旧签名，经 team-lead
      裁决 A 修复 commit `c076b51`，登记 INTENTIONAL_DIFFS 第 5 条。）

## 4. INTENTIONAL_DIFFS（对 Clip 真源的全部有意偏差）

1. **文件位置（R2）**：单测放 `vools/tests/sql/test_vsql_check_align.py`
   （计划原文 `tests/sql/` 被 py3.6 全量门禁排除且混有第四路未提交资产）。
2. **`Runtime._check_one` 期望日比较（S3）**：真源 `str(want)[:10]` 与
   yyyy-MM-dd 比较在 yyyymmdd 传入时恒不等（退回路径 fresh 表误判 stale）；
   本仓统一去 `-` 后按日期比较（保"退回可单测"意图）。
3. **文档位置（S10）**：`docs/sql/vsql_check_modes.md`（计划原文
   `vools/docs/`；本仓文档结构为根 `docs/`）。
4. **Clip 对拍**：真源缺席时 `pytest.skip`（本地 CI 不依赖 D 盘真源）。
5. **mock 签名回归修复（裁决 A）**：`tests/sql/test_vsql_api_sync_g1_g7.py`
   L86/L116/L211/L312 四处 mock 增 `row_expect=None` 形参（S6a API 变更
   回归修复，语义零变更）。

## 5. 硬约束核验

- 本仓独有能力全保留：emitter（Spark/PG/Oracle/Sqlite）、ordinals 展开、
  plan.json v1、parallel 执行器、`insert ... or create table`、WITH 直通、
  saveAsTable 兜底、show/describe/values 支持——基线 120 例含覆盖，
  S5 冒烟实证写入路径未回退。
- Runtime 不 import pyspark（grep 实证零命中）；tb_meta 运行时按需 import。
- plan.json v1 只增字段不升 version（golden `version==1` 断言）。
- py3.6 兼容：全套经 `.venv36` 清 env 跑通；AST 守卫（getattr 防御 3.6 无
  `NamedExpr`）。

## 6. 遗留（登记，不在本计划范围）

- `vools/tests/test_quinn.py` spark fixture JDK17 污染（前序遗留，单文件口径绿）。
- WSL 待解禁（计划 §6.1 已记载；`wsl.exe` 黑名单两次实测拦截，未绕行）。
- py3.6 import vools 性能基线（T0.1.3 裁决沿用 3.13 口径）。
- `--ignore` 收集顺序敏感段错误规避记录（numpy/networkx，前序 T0.5.3 已落档）。
