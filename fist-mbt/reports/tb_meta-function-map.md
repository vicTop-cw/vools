# A4.2 函数清单对照表 — tb_meta 三层 vs pyk/tb.py 元数据读取

生成：T0.4.1（executor-1）。对照口径：模块 AST 顶层公开函数/类（不含下划线私有）。

| 函数 / 类 | pyk/tb.py（保留） | pyk/tb_meta.py（本轮） | 处置结论 |
|---|---|---|---|
| `vicTableInfo` | 有（元数据读取主体） | 无 | tb.py 独占；tb_meta 不重写 TableInfo 逻辑 |
| `getCols` | 有 | 无 | tb.py 独占；tb_meta.profile_columns 直接调用 `tb.getCols` 取列清单 |
| `get_all_partitions` | 有 | 无 | tb.py 独占；tb_meta.probe_partitions 直接调用 `tb.get_all_partitions` 取分区 |
| `get_all_partitions_sorted` | 有 | 无 | tb.py 独占；probe_partitions 用 `order_desc=True` 复用 |
| `check_partition` / `check_partition_ex` / `check_max_date` | 有 | 无 | 到达检查保留在 tb.py；tb_meta 不做检查规则层 |
| `get_miss_dss` / `get_missing_dates` | 有 | 无 | tb.py 独占 |
| `probe_partitions` | 无 | 有 | 新增：分区覆盖探测（复用 tb.py 取数 + vkit.sql_rows 取 count） |
| `profile_columns` | 无 | 有 | 新增：列画像（distinct/null/min/max），SQL 只在本层构造一次，不重写 tb.py |
| `probe_enums` | 无 | 有 | 新增：枚举 TopN，走 vkit.sql_rows |
| `describe_table` | 无 | 有 | 新增：三段汇总（part / profile / enums），A4.1 判据 |
| `get_enums` | 无 | 有 | 新增：按列取已探测枚举明细 |
| `probe` / `record` / `check` / `scan_rules` / `_insert_rows`（真源 tb_meta.py） | 无 | 无 | 不搬迁：事实写入/规则层超出本轮三层职责，避免与 pyk 任务体系的 DAG 规则重复 |

结论：`tb_meta.__all__` 恰好五个公开函数，与 tb.py 的元数据读取函数零交集；
A4.2 自动化断言见 `pyk/tests/test_tb_meta.py::test_a4_2_no_duplicate_public_api_with_tb`。
