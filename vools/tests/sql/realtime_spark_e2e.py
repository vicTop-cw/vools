# -*- coding: utf-8 -*-
"""Spark 真实连库端到端：序数展开 SQL + create table 落盘 + show databases。

隔离 WorkBuddy shim 的运行方式：
  env -u PYTHONPATH -u PYTHONHOME \
    PYSPARK_PYTHON=<venv36 python> PYSPARK_DRIVER_PYTHON=<venv36 python> \
    HADOOP_HOME=E:/Tools/hadoop \
    <venv36 python> vools/tests/sql/realtime_spark_e2e.py

本机 winutils：E:/Tools/hadoop/bin/{winutils.exe,hadoop.dll}（已实测可用，含 Hadoop 3.x
的 NativeIO$Windows.access0 JNI 符号）。脚本自动探测 HADOOP_HOME，并显式注入
-Djava.library.path=<HADOOP_HOME>/bin —— 仅设 HADOOP_HOME 不够，PySpark 启动的 JVM
不会自动把 bin 加入 library path，会报 UnsatisfiedLinkError: NativeIO$Windows.access0。
找不到 winutils 则给出明确错误，不静默降级。
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


def _setup_hadoop():
    """定位 HADOOP_HOME 并写入 os.environ（Spark 启动前必须）。"""
    candidates = [
        os.environ.get("HADOOP_HOME"),
        "E:/Tools/hadoop",
        "C:/hadoop",
        "D:/hadoop",
    ]
    for c in candidates:
        if c and os.path.isfile(os.path.join(c, "bin", "winutils.exe")):
            os.environ["HADOOP_HOME"] = c.replace("\\", "/")
            return c
    raise RuntimeError(
        "未找到 winutils.exe；请设置 HADOOP_HOME 指向含 bin/winutils.exe 的目录")


HADOOP = _setup_hadoop()
from vools.sql import vsql
from pyspark.sql import SparkSession

WAREHOUSE = os.path.join(_ROOT, ".tmp_spark_warehouse")
if not os.path.isdir(WAREHOUSE):
    os.makedirs(WAREHOUSE)

spark = (SparkSession.builder.master("local[1]").appName("vsql-e2e")
         .config("spark.driver.extraJavaOptions",
                 "-Djava.library.path=%s/bin" % HADOOP)
         .config("spark.executor.extraJavaOptions",
                 "-Djava.library.path=%s/bin" % HADOOP)
         .config("spark.sql.sources.partitionOverwriteMode", "dynamic")
         .config("spark.sql.warehouse.dir", "file:///" + WAREHOUSE.replace("\\", "/"))
         .getOrCreate())
spark.sparkContext.setLogLevel("ERROR")
try:
    print("HADOOP_HOME:", HADOOP)
    df = spark.createDataFrame([(1, "x", "20260101"), (2, "y", "20260101")],
                               ["a", "b", "ds"])
    df.createOrReplaceTempView("src")

    # 1) 序数展开 SQL（case...end as 别名不参与占位）
    sql = ("select case when a > 1 then 'hi' else 'lo' end as flag, ds "
           "from src group by 1, 2 order by 1 desc")
    expanded = vsql.expand_ordinals(sql)
    print("EXPANDED:", expanded)
    got = [tuple(r) for r in spark.sql(expanded).collect()]
    assert got == [("lo", "20260101"), ("hi", "20260101")], got
    print("ROWS:", got)

    # 2) create table ... as + 序数展开 + 动态分区落盘
    # 用唯一表名，避免上次运行的 warehouse 残留导致 drop/create 冲突
    import uuid
    table = "vsql_t_" + uuid.uuid4().hex[:8]
    ddl = ("create table %s partition(ds) as " % table +
           "select case when a > 1 then 'hi' else 'lo' end as flag, ds "
           "from src group by 1, 2")
    rt = vsql.Runtime(spark=spark, vdf=lambda s: spark.sql(s))
    out = rt.run_statement(ddl)
    print("CREATE RESULT:", out)
    assert out["table"] == table and out["part_cols"] == ["ds"]
    rows = spark.sql("select * from %s order by flag" % table).collect()
    print("TABLE ROWS:", [tuple(r) for r in rows])
    assert [tuple(r) for r in rows] == [("hi", "20260101"), ("lo", "20260101")]

    # 3) show databases 表返回语句
    shows = spark.sql("show databases").collect()
    assert len(shows) >= 1
    print("[PASS] spark ordinals + create-table + show databases e2e")
except Exception as e:
    print("[FAIL]", type(e).__name__, str(e)[:400])
    raise
finally:
    spark.stop()
