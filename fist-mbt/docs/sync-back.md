# Clip → vools 回灌清单（防再次分叉）

> 生成：2026-11-24（FIST vools-toolchain-upgrade，W8/T0.8.1）
> 口径：计划 §4「复用 / 改造对照总表」+ §8.1 勘误 E1/E2。
> 原则：**真源在 vools，Clip 侧只留兼容 shim（re-export）**；本清单覆盖 W1–W6 全部模块（A8.1）。

## 一、W1–W6 模块对照（A8.1 覆盖表）

| 工作项 | Clip 侧源文件（原真源） | 行数 | vools 新落点 | 新落点行数 | 责任边界 | 处置状态 |
|---|---|---:|---|---:|---|---|
| W1 pack 协议 | `Jump/p0/compress_table.py` | 1752 | `vools/data/pack.py` | 739 | 协议核心（pack_bytes/unpack_rows）；PG/spark 适配在 pyk | 已搬迁；主签名对齐真源（E2） |
| W1 兼容薄壳 | `Jump/common/compress_pack.py` | 31 | `vools/data/pack.py`（经 shim 转发） | — | 按 HERE→../p0→../common 寻源，天然薄壳 | 保留（原已 <20%） |
| W2 vsql 编译 | `Jump/common/vsql.py` | 840 | `vools/sql/vsql/parser.py`+`runtime.py`+`emitter.py` | — | compile_text/compile_file 签名不变（A2.1） | 已搬迁拆分 |
| W2 vsql 运行时 | `Jump/common/vsql_runtime.py` | 735 | `vools/sql/vsql/runtime.py` | — | Runtime/deps_of/guard_readonly；不 import pyspark | 已搬迁拆分 |
| W3 DataFrame/vkit | `Jump/common/vkit.py` | 398 | `pyk/vools/pyk/vkit.py` | 427 | toCsv/sql_rows/run_sql_steps/ds_range | 已搬迁；⚠️ 默认库行为变更（见 §三） |
| W4 元数据画像 | `Jump/common/tb_meta.py` | 554 | `pyk/vools/pyk/tb_meta.py` | 253 | 五 API；分区读复用 tb.get_all_partitions | 已搬迁去重；表名配置化 |
| W5 p3 任务体系 | `Jump/common/look_upon.py` | 978 | `pyk/vools/pyk/look_upon.py` | 1813 | 表驱动 LookUpon（依赖 Spark DF） | 已回灌 cli_execute/jsonb/DAG deps |
| W5 轻量双后端 | `Jump/common/look_upon_x.py` | 800 | `vools/db/look_upon.py` | 625 | LookUponX + Pg/Jdbc 双后端；无 pyspark | 已搬迁；复用 db.postgresql |
| W6 JSON UDF | `Jump/common/json_udfs.py` | 418 | `pyk/vools/pyk/json_udfs.py` | 275 | 纯函数 + register_all 委托 vools.spark.udf | 已搬迁；注册样板唯一落点 |

合计：Clip 侧原真源 6506 行 → vools 侧对应模块（不含 W1 薄壳与拆分统计口径差异）。

## 二、Clip 侧 shim 化状态（A8.2）

A8.2 目标：Clip 侧对应文件不再是完整实现（行数 < 原 20%，或内容为 re-export）。

**实测与处置：**

- `compress_pack.py`（W1 薄壳）：31 行，本就是 re-export 转发，满足 <20%，无需改动。
- 其余 8 个模块（`compress_table/vsql/vsql_runtime/vkit/tb_meta/look_upon/look_upon_x/json_udfs`）：
  Clip 侧仍是完整实现，且被生产脚本深度依赖（扫描 `common/p0/p1/p2/p3` 的 import）：
  - `look_upon_x` 被 `inject_task/metatask/p2_clip_relay/p2_relay/p2_run/p3_run` 等 6+ 处引用；
  - `vkit` 被 `taskkit/tprobe` 引用；`vsql_runtime` 被 `tasks_worker/vsql/vsql_parallel` 引用；
  - `compress_pack` 被 `tasks_ready/compress_table/dispose_status/p2_status_writer` 引用。
- **风险（已上报 team-lead 待裁决）**：直接改为 `from vools.* import *` 存在行为漂移——
  `common/vkit.py::full_table` 默认库为 `ddsai_biz_nycindy_share_work`，
  而 `pyk/vools/pyk/vkit.py::full_table` 默认 `db=None`（破坏性变更已记入 CHANGELOG）；
  p2/p3 生产机是否已部署 `vools-pyk` 未经验证。贸然 shim 化会改变生产任务行为或导致 import 失败。
- 结论：**shim 化改写暂缓**，待 team-lead 裁决（是否授权改写生产真源 + 确认 p2/p3 已装 vools-pyk +
  是否接受 full_table 默认库变更）。
- **备份已就绪（非破坏）**：8 个候选文件共 6506 行已逐份复制到
  `D:/work/Clip/Jump/common/_backup_shim_20261124/`（compress_table/vsql/vsql_runtime/vkit/
  tb_meta/look_upon/look_upon_x/json_udfs），原文件未改动，可随时回滚。
- 拟采用的 shim 模板（裁决通过后执行，每文件 <20% 行）：
  `from vools.data.pack import *`（或对应 vools 落点）+ 保留 `__all__` 与少量兼容别名；
  compress_pack.py 已是该形态，无需改。

## 三、破坏性变更备忘（搬迁时已改，回灌需知）

| 项 | Clip 原行为 | vools 新行为 | 记录 |
|---|---|---|---|
| `vkit.full_table(tb)` | 默认库 `ddsai_biz_nycindy_share_work` | 默认 `db=None`（由调用方/default_db 决定） | CHANGELOG.md W3 |
| `vkit.toCsv` | 自有实现 | 与 `pyk/vkit.toCsv` 重叠，优先调用 | 计划 §4 |
| `look_upon.add_tasks` | 原签名 | 扩展；两种形态并存（轻量 + p3 表体系） | CHANGELOG.md W5 |
| `tb_meta` 四表名 | 硬编码 | `configs.tb_meta_tables()` + `PYK_TB_*` env 覆盖 | T0.4.2 |
| `json_udfs.register_all` | 返回 None | 返回 mapping（主理人已 accept） | T0.6.1 |

## 四、责任人与复查

- 责任人：executor-1（搬迁执行） / verifier（验收） / human_steward（真源改写裁决）。
- 复查触发：任一模块在 Clip 侧有新功能提交时，对照本表判断应回灌 vools 还是保留 Clip 专属。
- 状态：A8.1（清单覆盖 W1–W6）已满足；A8.2 的 8 个模块 shim 化待裁决（见 §二）。
