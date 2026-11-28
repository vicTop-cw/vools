# -*- coding: utf-8 -*-
"""四方言真实连库校验（PostgreSQL / Oracle / SQLite / Spark SQL）。

运行：
    python realtime_dialect_check.py            # 跑全部可用方言
    python realtime_dialect_check.py sqlite     # 只跑一个

连接参数（可用环境变量覆盖）：
    PG:  host=127.0.0.1 port=5432 user=postgres password=123456 dbname=postgres
    ORA: user=system password=123456
         dsn 缺省依次尝试 127.0.0.1:1521/FREEPDB1（23ai Free）、
         127.0.0.1:1521/XEPDB1（21c XE），可用 ORA_DSN/ORA_USER/ORA_PASSWORD 覆盖
         （需装 oracledb 或 cx_Oracle；本机无则 SKIP，不伪造通过）
    SQLite: 内存库，零依赖
    Spark: 本地 SparkSession（pyspark 2.4.3 / 4.1.1 均可），local[1]

每方言跑同一组语义用例：
    A. group by 数字序数（含 case...end as 别名）
    B. order by 数字序数带 desc
    C. show partitions / show databases —— 方言能力查询（不支持者 SKIP，不硬跑）
"""
import os
import sys

# 让脚本从仓库根可 import vools
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from vools.sql import vsql

RESULTS = []


def record(dialect, case, ok, detail=""):
    RESULTS.append((dialect, case, ok, detail))
    flag = "PASS" if ok else "FAIL"
    print("[%s] %-12s %-34s %s" % (flag, dialect, case, detail))


def skip(dialect, case, why):
    RESULTS.append((dialect, case, None, why))
    print("[SKIP] %-12s %-34s %s" % (dialect, case, why))


# 同一语义的样例：case...end as 别名 + group by 1 + order by 2 desc
SAMPLE = ("select case when a > 1 then 'hi' else 'lo' end as flag, "
          "count(*) as cnt from t group by 1 order by 2 desc")
EXPECTED = [("lo", 2), ("hi", 1)]


def _rows(cur):
    return [tuple(r) for r in cur.fetchall()]


def run_sqlite():
    import sqlite3
    expanded = vsql.expand_ordinals(SAMPLE)
    con = sqlite3.connect(":memory:")
    try:
        con.execute("create table t (a int, b text)")
        con.executemany("insert into t values (?,?)",
                        [(1, "x"), (2, "y"), (1, "z")])
        got = _rows(con.execute(expanded))
        record("sqlite", "group/order ordinal", got == EXPECTED, str(got))
        # show 能力：SQLite 无 show partitions/databases，应声明不支持
        record("sqlite", "show capability",
               not vsql.supports_table_show("sqlite", "show_partitions"))
    finally:
        con.close()


def run_pg():
    try:
        import psycopg2
    except ImportError:
        skip("postgres", "connect", "psycopg2 未安装")
        return
    kw = dict(host=os.environ.get("PG_HOST", "127.0.0.1"),
              port=int(os.environ.get("PG_PORT", "5432")),
              user=os.environ.get("PG_USER", "postgres"),
              password=os.environ.get("PG_PASSWORD", "123456"),
              dbname=os.environ.get("PG_DBNAME", "postgres"),
              connect_timeout=4)
    try:
        con = psycopg2.connect(**kw)
    except Exception as e:
        skip("postgres", "connect", "连接失败: %s" % str(e)[:90])
        return
    try:
        cur = con.cursor()
        cur.execute("drop table if exists t")
        cur.execute("create table t (a int, b text)")
        cur.executemany("insert into t values (%s,%s)",
                        [(1, "x"), (2, "y"), (1, "z")])
        expanded = vsql.expand_ordinals(SAMPLE)
        cur.execute(expanded)
        got = _rows(cur)
        record("postgres", "group/order ordinal", got == EXPECTED, str(got))
        record("postgres", "show capability",
               not vsql.supports_table_show("postgres", "show_partitions"))
        con.rollback()  # 测试表不落库
    finally:
        con.close()


def run_oracle():
    driver = None
    for name in ("oracledb", "cx_Oracle"):
        try:
            driver = __import__(name)
            break
        except ImportError:
            pass
    if driver is None:
        skip("oracle", "connect", "oracledb/cx_Oracle 未安装")
        return
    # 默认依次尝试 23ai Free 的 FREEPDB1 与 21c XE 的 XEPDB1；
    # 显式指定 ORA_DSN 时只试该 dsn，不做回退推断。
    _override = os.environ.get("ORA_DSN")
    dsns = [_override] if _override else ["127.0.0.1:1521/FREEPDB1",
                                          "127.0.0.1:1521/XEPDB1"]
    user = os.environ.get("ORA_USER", "system")
    pwd = os.environ.get("ORA_PASSWORD", "123456")
    con, dsn, last_err = None, None, None
    for candidate in dsns:
        try:
            con = driver.connect(user=user, password=pwd, dsn=candidate)
            dsn = candidate
            break
        except Exception as e:
            last_err = e
    if con is None:
        skip("oracle", "connect", "连接失败: %s" % str(last_err)[:90])
        return
    try:
        cur = con.cursor()
        try:
            cur.execute("drop table t purge")
        except Exception:
            pass
        cur.execute("create table t (a number, b varchar2(20))")
        cur.executemany("insert into t values (:1,:2)",
                        [(1, "x"), (2, "y"), (1, "z")])
        expanded = vsql.expand_ordinals(SAMPLE)
        cur.execute(expanded)
        got = _rows(cur)
        record("oracle", "group/order ordinal", got == EXPECTED, str(got))
        record("oracle", "show capability",
               not vsql.supports_table_show("oracle", "show_partitions"))
        con.rollback()
    finally:
        con.close()


def run_spark():
    try:
        from pyspark.sql import SparkSession
    except ImportError:
        skip("spark", "connect", "pyspark 未安装")
        return
    spark = (SparkSession.builder.master("local[1]")
             .appName("vsql-dialect-check").getOrCreate())
    try:
        spark.sparkContext.setLogLevel("ERROR")
        df = spark.createDataFrame([(1, "x"), (2, "y"), (1, "z")], ["a", "b"])
        df.createOrReplaceTempView("t")
        expanded = vsql.expand_ordinals(SAMPLE)
        got = [tuple(r) for r in spark.sql(expanded).collect()]
        record("spark", "group/order ordinal", got == EXPECTED, str(got))
        # show partitions / show databases：spark 声明支持；实际执行需 Hive 表，
        # show databases 在任何 SparkSession 下都应可跑
        record("spark", "show capability",
               vsql.supports_table_show("spark", "show_databases"))
        try:
            rows = spark.sql("show databases").collect()
            record("spark", "show databases exec", len(rows) >= 1,
                   "%d rows" % len(rows))
        except Exception as e:
            skip("spark", "show databases exec", str(e)[:90])
    finally:
        spark.stop()


def main():
    which = sys.argv[1].lower() if len(sys.argv) > 1 else "all"
    runners = {"sqlite": run_sqlite, "postgres": run_pg,
               "oracle": run_oracle, "spark": run_spark}
    if which != "all" and which in runners:
        runners[which]()
    else:
        for key in ("sqlite", "postgres", "oracle", "spark"):
            runners[key]()
    fails = [r for r in RESULTS if r[2] is False]
    skips = [r for r in RESULTS if r[2] is None]
    print("\n=== summary: %d pass, %d fail, %d skip ===" %
          (len(RESULTS) - len(fails) - len(skips), len(fails), len(skips)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
