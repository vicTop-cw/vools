# vools.sql.vsql 对齐 Clip 最新版计划（2026-11-29）

> 真源：`D:/work/Clip/Jump/common/vsql.py` + `vsql_runtime.py`（2026-11-28 已上线 depgate/resgate，NFS `AAAAA/decos` + HDFS `vic/` 双写）
> 本仓现状：2026-11-24 W2 从 Clip 搬迁（`parser.py` / `runtime.py` / `emitter.py` / `ordinals.py` / `plan.py` / `parallel.py`），检查站仍是搬迁时的旧语义
> 目标：**行为层与 Clip 对齐**；本仓已有的 emitter / ordinals / plan / parallel / saveAsTable 等扩展全部保留，不回退

---

## 1. Clip 这次新增了什么（对齐目标）

| 能力 | Clip 实现 | 语义 |
|---|---|---|
| **depgate（依赖闸门）** | `vsql.py::_meta_check`(L784) + `vsql_runtime.py::check_tables`(L822) / `_depgate_one`(L849) | 自动提取本段依赖表 → 走 `tb_meta.probe(use_cache=True)`：**先读当日事实缓存**（`vic_tb_part_daily` 等），命中且 `part_ds >= 期望日` 直接判定；未命中/落后才探测并落盘。分区表看 `part_ds`，非分区表看 `row_cnt > 0`。期望日：`need=` > `run_date` > 生产当天 |
| **`--@depgate`** | `vsql.py::compile_text` L346 | `--@check` 的显式别名（mode 仍为 `meta`，日志改叫 depgate） |
| **resgate（结果核验）** | `vsql.py::_res_check`(L827) + `vsql_runtime.py::result_check`(L890) / `_row_ok`(L932) | 产出 DataFrame 时核验行数；`insert/create ... <query>` 在**写入前**核验，0 行直接阻断。默认只 `limit(1)` 判非空；给了 `min/max/expect` 才精确 `count()` |
| **`--@resgate` / `--@check result`** | `vsql.py::_parse_check` L439、L351 | 结果核验模式；`result=off` 可关掉 depgate 放行后的默认非空核验 |
| **写入行数回执** | `vsql_runtime.py::_dyn_write`(L512) `row_expect=` | 写入前算 `rows/empty` 并在回执里返回，供 resgate 判定 |
| **`run_statement(sql, row_expect=None)`** | `vsql_runtime.py` L420 | 把 resgate 参数透传到 insert/create 的 DataFrame 写入路径 |
| **`_parse_check` 新参数** | `vsql.py` L439 | 新增 `result`（on/off）、`min=`、`max=`；mode 新增 `result`；`dep`/`depgate` head |
| **重复列名去重** | `vsql_runtime.py::_dyn_write` | `union all` 裸 null 会产生同名列，写入前 `toDF(*uniq)` 重命名（2026-11-26 修复） |

---

## 2. 本仓差距矩阵

| 项 | Clip（目标） | vools 现状 | 差距 |
|---|---|---|---|
| `@check` 模式 | `meta(depgate)` / `assert` / `tb` / `result` | `meta` / `assert` / `tb` | 缺 `result` |
| `--@depgate` / `--@resgate` | 支持 | 不支持（未知注解报错） | 缺 |
| `_parse_check` 参数 | `need wait skip meta expect min max result rule tb part fixed metric col op thr` | 同左，缺 `min/max/result` | 补 3 个键 + 约束校验 |
| 依赖判定后端 | `tb_meta.probe` 缓存优先 + `part_ds/row_cnt` | `get_modify_times` 倒排首条 `modify_time` | **整段替换** |
| `run_date` 默认 | `need > run_date > prod_date` | `need > prod_date` | 补 `run_date` |
| 结果核验 | `result_check` / `_row_ok` / `_res_check` | 无 | 新增 |
| 写入前空数据保护 | `_dyn_write(row_expect)` | `_write_df_to_table` 无行数检查 | 新增（保留其 saveAsTable/or-create 分支） |
| `run_statement` 签名 | `(sql, row_expect=None)` | `(sql)` | 加参数并透传 |
| 重复列名去重 | 有 | **无** | 从 Clip 回移 |
| 日志措辞 | `depgate:` / `resgate:` | `check:` | 对齐（便于日志检索） |
| plan schema | 无 plan（Clip 不做） | `plan_schema.md` v1：`check_mode = meta/assert/tb/null` | 增补 `result` 与 depgate 别名说明（**只追加字段，不破 v1**） |

> 本仓独有、Clip 没有的能力（**不要删**）：emitter（Spark/PG/Oracle/Sqlite）、ordinals 展开、plan.json v1、parallel 执行器、`insert ... or create table`、`WITH` 直通、`saveAsTable` 兜底、`show/describe/values` 表返回语句支持。

---

## 3. 实施步骤

### P0 语义对齐（必须，1~2 天）

**S1 `parser.py::_parse_check`（约 L411）**
- `o` 增加 `"min": None, "max": None, "result": None`。
- head 分派：`result|resgate|res` → `mode="result"`；`dep|depgate` → `mode="meta"`；`assert` 保持。
- token 解析新增：
  - `min=/max=`：必须整数，否则 `ParseError`；
  - `result=on|off|0|1|skip` → bool（`False` 表示 depgate 放行后不做 result 检查）；
- 冲突校验与 Clip 一致：`rule/tb` 不能与 `assert/result` 同用；`skip` 不能与 `assert/result/expect` 同用；`assert/result` 不支持 `wait`。

**S2 `parser.py::compile_text`（约 L323）**
- 新增注解分派：
  - `name == "depgate"` → `_parse_check("dep " + rest, ...)`
  - `name == "resgate"` → `_parse_check("result " + rest, ...)`

**S3 `runtime.py::check_tables`（L827）/ 新增 `_depgate_one`**
- 逐表：`import tb_meta` 成功 → `tb_meta.probe(db, tb, selector="latest", run_date=want_ds, count=True, write=True)`；
  - `err` → fail；
  - `has_ds_part==1`：`part_ds >= want_ds` 才 ok，失败原因写 `stale(part_ds=...<...)`；
  - 否则 `row_cnt > 0` 才 ok；
  - 命中缓存时 `src == "cache"`，日志/失败原因带上 `src`。
- `import tb_meta` 失败（本地单测）→ 退回现有 `_check_one`（`get_modify_times`），保证可单测。
- 期望日改为 `need or self.run_date or self.prod_date()`，统一 `yyyymmdd`。
- cache key 改 `(table, want_ds)`，避免跨日期复用。

**S4 `runtime.py` 新增 `result_check` / `_row_ok`**
- 与 Clip 同签名：`result_check(res, min_rows=None, max_rows=None, expect=None)`，返回 `{kind, rows, empty, bad, actual}`。
- 输入兼容：`_write_df_to_table` 回执 dict（带 `rows/empty`）、Spark DF（`limit(1).count()` 判非空；有 min/max/expect 才 `count()`）。
- `_row_ok` 支持 `>= > <= < =` 与裸数字（视为 `>=`）。

**S5 `runtime.py::run_statement(sql, row_expect=None)`（L512）**
- 签名加 `row_expect`；所有走 `_write_df_to_table` / `_create_or_insert` 的分支透传。
- `_write_df_to_table(df, target, pcols, mode, row_expect=None)`：
  - 写入前：`exact = min/max/expect 是否有值`；exact → `rows = out.count()`；否则 `empty = out.limit(1).count()==0`；
  - 回执 `{"table","mode","part_cols","rows","empty"}`；
  - **同时回移 Clip 的重复列名去重**：`names → uniq → df.toDF(*uniq)` 再按 `order` 选择列。
- `_create_or_insert(..., row_expect=None)` 一并透传；`saveAsTable` 兜底保持不重复写数据。

**S6 `parser.py::_exec_one`（L774）**
- 新增 `need_result` 判定：
  - `check_mode == "result"` → True；
  - 默认 depgate 分支 → `bool(seg.check and opts.get("result") is not False)`；
  - 全局 `check=True` 的无注解段不做 result 检查。
- 执行前构造 `row_expect = {"min","max","expect"}`，`rt.run_statement(st, row_expect=...)`。
- 每条语句后 `_res_check(rt, tag, res, opts, log)`：非 DataFrame/写入回执 → 跳过；`err` → 只记日志不阻断；`bad`/`empty` → 抛 `VsqlError`。
- `_meta_check` 日志改 `depgate:`，失败首行 `depgate 依赖表未就绪：%d/%d`，失败项展示 `part_spec + reason`。
- `assert` 分支里的 `meta=1` 调 `_meta_check` 逻辑不变。

### P1 IR / 契约（1 天）

**S7 `plan_schema.md`**
- `check_mode` 枚举补 `"result"`；说明 `meta` 即 depgate（`--@depgate` 等价）。
- `check_opts` 补 `min`/`max`/`result` 三个键的类型与含义（`min/max` int，`result` bool）。
- 明确 v1 兼容规则：新增键为可选，读取方必须忽略未知键；不升 version。

**S8 `plan.py` / `emitter.py`**
- 确认 `check_opts` 原样序列化/反序列化（不做白名单裁剪，否则新键会丢）。
- round-trip 用例补 `--@depgate need=...` / `--@resgate min=1`。

### P2 测试与文档（1 天）

**S9 单测（新增 `tests/sql/test_vsql_check_align.py`，与现有 `test_vsql_api_sync_g1_g7.py` 并列）**
- 解析：`--@check` → `meta`；`--@depgate` → `meta`；`--@resgate min=1` → `result`；`--@check result expect=>0` → `result`；`--@depgate result=off` → `opts["result"] is False`。
- 冲突：`--@check skip assert ...`、`--@check result wait(...)`、`--@check min=x` 必须 `ParseError`。
- `result_check`：空 DF / 非空 DF / `min=3` / `expect=>0` / 写入回执 0 行。
- `check_tables`：用假 `tb_meta`（monkeypatch `sys.modules["tb_meta"]`）验证三条路径：缓存命中、`part_ds` 落后 → 重探、非分区表 `row_cnt=0` → 失败；并断言 `probe(use_cache=True)` 被调用。
- `_write_df_to_table`：重复列名 df（mock `toDF/select/write`）不抛 ambiguous，且 `row_expect` 回执含 rows/empty。

**S10 golden / 文档**
- 新增 plan golden：`depgate_need`、`resgate_min`、`result_off`、`assert_meta`。
- 更新 `parser.py` 顶部 DSL 注释块（与 Clip docstring 同步）。
- 在 `vools/docs/` 增补一页 `vsql_check_modes.md`（depgate/resgate 用法与示例）。
- 复用 `tests/clip_parity` 现有对拍思路：同一模板分别走 Clip 与 vools，断言 `emit-sql` 逐字一致、`@check` 解析结果一致。
- 同步刷新 `fist-mbt/tmp/truth/{vsql.py,vsql_runtime.py}`（当前是 2026-11-24 快照）：若它作为"与 Clip 最新版对拍"的参考，必须在本轮对齐后从 Clip 重新取；若定位是"冻结基线"，则在文件头写明版本与对齐差异。

---

## 4. 兼容与不变量

- `compile_text/compile_file` 对外签名与返回结构不变（沿用 A2.1）。
- 旧模板行为不回退：没有 `@check` 的段完全不做事；`@check assert` / `tb=` / `rule=` 语义不变。
- `plan.json` v1 只增字段不改字段，旧读端忽略未知键仍可用。
- `Runtime` 仍不 import pyspark；`tb_meta` 也是运行时按需 import（本仓既有约定）。
- `parallel.py` 的 `job._exec_one` 调用签名不变（多出的 `row_expect` 在 `_exec_one` 内部构造）。

## 5. 风险与回退

| 风险 | 对策 |
|---|---|
| `tb_meta.probe` 在非 Spark 环境不可用，导致单测/CLI 失败 | 保留 `get_modify_times` 回退分支；单测用假模块 |
| 动态分区 overwrite 的旧分区残留（2026-11-28 生产踩过：整表 2×） | 本计划不改变写入模式；在文档里补一条告警：全历史重算表建议先 drop/truncate，或显式 `result=off` 时也要确认分区覆盖范围 |
| `row_expect` 增加一次 count/limit 作业 | 默认只 `limit(1)`；只有显式 min/max/expect 才 `count()` |
| 与 vsql-mbt 的 plan 字段命名漂移 | 同步更新 `plan_schema.md`；vsql-mbt 侧按其对齐计划（`PLAN_ALIGN_CLIP_20261129.md`）消费 |

## 6. 验收清单

- [ ] `--@check` / `--@depgate` / `--@resgate` / `--@check result` / `result=off` 全部可解析
- [ ] 依赖判定走 `tb_meta.probe(use_cache=True)`；重复检查同表只探一次
- [ ] 写入前 0 行可被阻断；`min/max/expect` 生效
- [ ] 重复列名 df 写入不报 ambiguous
- [ ] `plan.json` round-trip 保留新字段
- [ ] 旧 golden 全绿；新增 4 个 golden 全绿
- [ ] `python -m pytest tests`（相关子集）通过
