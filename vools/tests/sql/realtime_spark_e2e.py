# -*- coding: utf-8 -*-
"""Spark 真实连库：展开后的 group by / order by 数字序数 SQL 可执行。

隔离 WorkBuddy shim 的运行方式：
  env -u PYTHONPATH -u PYTHONHOME \
    PYSPARK_PYTHON=<venv36 python> PYSPARK_DRIVER_PYTHON=<venv36 python> \
    <venv36 python> vools/tests/sql/realtime_spark_e2e.py

说明：create table ... saveAsTable 需 winutils.exe（Windows Spark 写 Hive 表
的外部依赖，本机缺失），故本脚本只验证 SQL 执行层；建表写入路径由离线 fake DF
测试（test_vsql_ordinals_dialects.py）覆盖，运行环境实测留待具备 winutils 的机器。
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from vools.sql import vsql
from pyspark.sql import SparkSession

spark = (SparkSession.builder.master("local[1]").appName("vsql-e2e")
         .config("spark.sql.sources.partitionOverwriteMode", "dynamic")
         .getOrCreate())
spark.sparkContext.setLogLevel("ERROR")
try:
    df = spark.createDataFrame([(1, "x", "20260101"), (2, "y", "20260101")],
                               ["a", "b", "ds"])
    df.createOrReplaceTempView("src")
    sql = ("select case when a > 1 then 'hi' else 'lo' end as flag, ds "
           "from src group by 1, 2 order by 1 desc")
    expanded = vsql.expand_ordinals(sql)
    print("EXPANDED:", expanded)
    got = [tuple(r) for r in spark.sql(expanded).collect()]
    print("ROWS:", got)
    assert got == [("lo", "20260101"), ("hi", "20260101")], got
    # show databases 也是表返回语句，Spark 原生支持
    shows = spark.sql("show databases").collect()
    assert len(shows) >= 1
    print("[PASS] spark expanded-ordinal SQL + show databases e2e")
except Exception as e:
    print("[FAIL]", type(e).__name__, str(e)[:300])
    raise
finally:
    spark.stop()
