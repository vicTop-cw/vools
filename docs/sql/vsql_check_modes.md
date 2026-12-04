# vsql check 模式：depgate（依赖闸门）与 resgate（结果核验）

> 2026-11-29 vsql 对齐 Clip 2026-11-28（计划 `PLAN_vsql_align_clip_20261129.md`）。
> 语法解析与执行语义逐字对齐 Clip 真源 `common/vsql.py` / `common/vsql_runtime.py`。
> **语法真源**以 `vsql-mbt/SYNTAX/vsql_syntax.md`（唯一真源）为准；Clip 为**行为基准**。

## 一图速查

| 写法 | 模式 | 含义 |
|---|---|---|
| `--@check` | depgate（meta） | 依赖闸门（默认）：自动提取本段依赖表 → tb_meta 探针 → 未到达拦截 |
| `--@depgate` | depgate（meta） | 同 `--@check`（推荐写法，见名知意） |
| `--@check need=20261128` | depgate | 覆盖期望日期（need > run_date > 生产当日，统一 yyyymmdd） |
| `--@check result=off` | depgate | 放行后**不做**结果核验 |
| `--@resgate [min=1 max=.. expect=>0]` | resgate（result） | 结果核验：产出 DataFrame / 写入行数核验 |
| `--@check result [min=1]` | resgate | 同 `--@resgate` |
| `--@check assert expect=>0` | assert | 只读断言（单行单列，不执行业务） |
| `--@check rule=KEY` / `--@check tb=db.tb ...` | tb | 单表规则判定 |

## depgate：依赖闸门（默认模式）

```sql
--@depgate need=20261128
insert overwrite table db.target select * from db.src ;
```

判定链路（与 Clip precheck 一致）：

1. 自动从本段 SQL 提取依赖表；
2. `tb_meta.probe(db, tb, selector="latest", run_date=want_ds, count=True, write=True)`
   —— **当日事实缓存优先**：缓存命中且分区不落后直接判定，未命中才真正探测并落盘；
3. 分区表：`part_ds >= want_ds` 才放行，否则报
   `stale(part_ds=...<... src=...)`；
4. 非分区/全量表：`row_cnt > 0` 才放行，否则报 `empty(row_cnt=0 src=...)`；
5. 无 tb_meta（本地单测）退回 `get_modify_times` 倒排首条；
6. 期望日：`need=` 显式指定 > 运行日 `run_date` > 生产成本地当天，统一 yyyymmdd；
7. 缓存 key 为 `(table, want_ds)`——同表同日只探一次，跨日期不复用。

失败示例：

```
seg1  depgate 依赖表未就绪：1/2
  x db.src  ds=20261127  stale(part_ds=20261127<20261128 src=cache)
```

## resgate：结果核验

```sql
--@resgate min=1 expect=>0
insert overwrite table db.target select ... ;
```

- 依赖闸门放行后**默认顺带**做非空核验（`result=off` 关闭）；
- `--@check result [min=N] [max=N] [expect=>0]` 显式声明为核验段；
- 无 `min`/`max`/`expect` 时只做 `limit(1)` 非空检查（便宜）；
  给了任一才做精确 `count()`；
- 0 行 → `resgate 结果为 0 行，已阻断写入/继续`；行数不满足 → `resgate 未通过：rows=...`；
- `expect` 支持 `>= > <= < =` 与裸数字（视为 `>=`）；
- 写入回执 `{table, mode, part_cols, rows, empty}`；重复列名（如
  `union all` 裸 NULL）写入前自动去重，不会报 `Reference 'xxx' is ambiguous`。

## plan.json（v1）

- `check_mode` 枚举：`meta`（depgate）/ `result`（resgate）/ `assert` / `tb` / null；
- `check_opts` 新增可选键：`min`（int）、`max`（int）、`result`（bool）；
- 只增字段不升 version；读取方必须忽略未知键；序列化原样保留不做裁剪。
  详见 `vools/sql/vsql/plan_schema.md`。

## 测试

- 解析与冲突：`vools/tests/sql/test_vsql_check_align.py`；
- plan golden：`vools/tests/sql/golden/{depgate_need,resgate_min,result_off,assert_meta}.json`；
- 对拍：真源 `D:/work/Clip/Jump/common` 可用时自动运行 Clip/vools 双侧解析与语义比对。
