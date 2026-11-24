# T0.6.2 p3 JSON UDF 注册调用验证记录（A6.1）

日期：2026-11-24　执行者：executor-1　环境：真 3.6.8（E:/Python36，无 pyspark）+ aider-venv 3.12.13。

## 验证口径

- 无真集群：`sys.modules` 注入假 `pyspark.sql.functions/types`，`MockSpark` 记录
  `udf.register` 调用轨迹，并对 `select json_*(j...)` 做简化投影执行。
- A6.1 实测：注册 8 个 JSON UDF 后，mock `spark.sql` 返回列
  `paths / leaves / tops / v / has_v / typ / size`，值与纯函数层一致
  （`json_get(j,'a.b')='2'`、`json_has=True`、`json_type='array'`、`json_arr_size=2`）。
- 注册委托：注册动作经 `vools.spark.udf.register_udfs` 一次完成，
  `pyk/vools/pyk/json_udfs.py` 内零 `spark.udf.register` 调用（AST 断言，A6.2）。
- **真机待验**：p3 Spark 2.4.3 + pandas_udf 在真实 executor 上的注册与
  `spark.sql` 返回列；`register_plain` 的 `addPyFile` 分发。未伪造集群成功。

## 实测计数

| 判据 | 真 3.6.8 | 3.12.13 |
|---|---|---|
| `pyk/tests/test_json_udfs_p3.py` | `... [100%]` 3 passed | `... [100%]` 3 passed |
| pyk + core 合并全量 | 0 fail | 0 fail |

单测文件：`pyk/tests/test_json_udfs_p3.py`（3 例：注册后 SQL 列、注册轨迹委托、py3.6 AST 守卫）。
