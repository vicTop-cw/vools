# -*- coding: utf-8 -*-
"""vsql 序数展开 + insert/create 表返回语句 + or create table 契约（离线部分）。

覆盖：
  - group by / order by 数字序数展开成 SELECT 表达式本体（尤其 case...end as xxx）
  - insert [into|overwrite] [or create table] T [partition(...)] <表返回SQL>
  - create table [if not exists] T [partition(...)] <表返回SQL>
  - show partitions / show databases / describe 等方言表返回语句

py3.6 兼容：禁 f-string / walrus / dataclasses。
四方言真实连库用例另见 tests_realtime/（PG/Oracle/SQLite/Spark）。
"""
import sqlite3

import pytest

from vools.sql import vsql
from vools.sql.vsql import ordinals as O


# ==================== 序数展开（纯文本，方言无关） ====================

def test_ordinal_case_end_expands_expression_not_alias():
    """用户裁决：case...end as xxx 的 xxx 不能代替 1，必须展开表达式本体。"""
    sql = ("select case when a > 0 then 1 else 0 end as flag, b "
           "from t group by 1")
    out = O.expand_ordinals(sql)
    assert "group by case when a > 0 then 1 else 0 end" in out
    assert "group by flag" not in out
    assert "as flag" in out          # SELECT 侧别名保留


def test_ordinal_order_by_keeps_direction():
    sql = "select a, count(*) as cnt from t group by 1 order by 2 desc"
    out = O.expand_ordinals(sql)
    assert "group by a" in out
    assert "order by count(*) desc" in out


def test_ordinal_implicit_alias_and_cast():
    assert "group by a" in O.expand_ordinals(
        "select a x, b y from t group by 1")
    assert "order by cast(x as int)" in O.expand_ordinals(
        "select cast(x as int) as v from t order by 1")


def test_ordinal_does_not_touch_arithmetic_or_subquery():
    """1+2 不误伤；子查询内的 group by 1 不改（作用域不同）。"""
    s1 = "select a from t group by 1+2"
    assert O.expand_ordinals(s1) == s1
    s2 = "select a from t where x in (select y from u group by 1) group by 1"
    out = O.expand_ordinals(s2)
    assert "in (select y from u group by 1)" in out
    assert out.rstrip().endswith("group by a")


def test_ordinal_no_group_order_is_noop():
    s = "select a, b from t where a > 1"
    assert O.expand_ordinals(s) == s
    assert O.expand_ordinals("") == ""
    assert O.expand_ordinals(None) is None


def test_ordinal_having_boundary_keeps_spaces():
    sql = ("select case when a>0 then 1 else 0 end as flag, b from t "
           "group by 1 having count(*)>1 order by 2 desc")
    out = O.expand_ordinals(sql)
    assert "end having count(*)>1 order by b desc" in out
    assert "group bycase" not in out and "bya" not in out


def test_ordinal_multi_statement_does_not_leak_across():
    """多语句：只展开第一条；后续语句不得套用第一条的 SELECT 项（防串味错值）。"""
    sql = "select a, b from t group by 1; select c, d from u order by 2"
    out = O.expand_ordinals(sql)
    assert out == "select a, b from t group by a; select c, d from u order by 2"


def test_ordinal_trailing_semicolon_single_statement():
    assert O.expand_ordinals("select a, b from t group by 1;") == \
        "select a, b from t group by a;"


def test_ordinal_select_star_not_expanded():
    """`select *` 的序数不展开：`group by *` 非法，宁可不展开。"""
    s = "select * from t group by 1"
    assert O.expand_ordinals(s) == s


# ==================== SQLite 真连库：序数展开后可跑 ====================

def test_sqlite_real_group_by_ordinal_expanded():
    """SQLite 原生支持序数；但展开后也必须语义一致（真实执行）。"""
    con = sqlite3.connect(":memory:")
    try:
        con.execute("create table t (a int, b text)")
        con.executemany("insert into t values (?,?)",
                        [(1, "x"), (2, "y"), (1, "z")])
        raw = ("select case when a > 1 then 'hi' else 'lo' end as flag, "
               "count(*) as cnt from t group by 1 order by 2 desc")
        expanded = O.expand_ordinals(raw)
        rows_raw = con.execute(raw).fetchall()
        rows_exp = con.execute(expanded).fetchall()
        assert rows_raw == rows_exp == [("lo", 2), ("hi", 1)]
    finally:
        con.close()


# ==================== insert/create 表返回语句（离线 fake DF） ====================

class _FakeConf(object):
    def __init__(self, log):
        self.log = log

    def get(self, k):
        return "old-" + k

    def set(self, k, v):
        self.log.append((k, v))


class _FakeSpark(object):
    def __init__(self):
        self.log = []
        self.conf = _FakeConf(self.log)


class _FakeDF(object):
    columns = ["a", "ds"]

    def __init__(self, sql, calls, spark, existing=False):
        calls.append(("vdf", sql))
        self.calls = calls
        self.sparkSession = spark
        self._existing = existing

    def create_only(self, t, part_cols=None, drop_if_exists=False):
        self.calls.append(("create_only", t, tuple(part_cols or ()), drop_if_exists))
        if self._existing:
            raise RuntimeError("table %s already exists" % t)
        return {"t": t}

    def select(self, *cols):
        self.calls.append(("select", cols))
        return self

    class _Write(object):
        def __init__(self, df):
            self.df = df

        def mode(self, m):
            self.df.calls.append(("mode", m))
            return self

        def insertInto(self, t):
            self.df.calls.append(("insertInto", t))

    @property
    def write(self):
        return self._Write(self)


def _rt(calls, existing=False):
    spark = _FakeSpark()

    def vdf(sql):
        return _FakeDF(sql, calls, spark, existing=existing)

    return vsql.Runtime(vdf=vdf, spark=spark), spark


def test_insert_or_create_table_runs_returning_sql_and_creates():
    """insert overwrite or create table T [partition(...)] <表返回SQL>。"""
    calls = []
    rt, spark = _rt(calls)
    out = rt.run_statement(
        "insert overwrite or create table db.t partition(ds) "
        "show partitions db.src")
    assert out["table"] == "db.t" and out["part_cols"] == ["ds"]
    assert out["create_only"] == {"t": "db.t"}
    assert any(k == "vdf" and "show partitions" in str(v).lower()
               for k, v in calls)
    assert ("insertInto", "db.t") in calls
    assert ("mode", "overwrite") in calls
    assert ("hive.exec.dynamic.partition.mode", "nonstrict") in spark.log


def test_insert_into_or_create_table_select_tail():
    """or create table 尾部接普通 select 也走建表+写入。"""
    calls = []
    rt, _ = _rt(calls)
    out = rt.run_statement(
        "insert into or create table db.u partition(ds) "
        "select case when a>0 then 1 else 0 end as flag, '20260102' as ds from src")
    assert out["table"] == "db.u"
    assert ("create_only", "db.u", ("ds",), False) in calls
    assert ("insertInto", "db.u") in calls
    assert ("mode", "append") in calls


def test_create_table_show_databases_tail():
    """create table ... [partition(...)] show databases 走表返回路径。"""
    calls = []
    rt, _ = _rt(calls)
    out = rt.run_statement("create table db.d partition(ds) show databases")
    assert out["table"] == "db.d"
    assert any(k == "vdf" and "show databases" in str(v).lower()
               for k, v in calls)
    assert ("insertInto", "db.d") in calls


def test_create_table_if_not_exists_describe_tail():
    calls = []
    rt, _ = _rt(calls)
    out = rt.run_statement("create table if not exists db.x partition(ds) describe db.y")
    assert out["table"] == "db.x"
    assert any(k == "vdf" and "describe" in str(v).lower() for k, v in calls)


def test_or_create_existing_table_still_writes():
    """表已存在时 create_only 抛 already exists → 视为幂等，继续写入。"""
    calls = []
    rt, _ = _rt(calls, existing=True)
    out = rt.run_statement(
        "insert overwrite or create table db.t partition(ds) show partitions db.src")
    assert out["table"] == "db.t"
    assert ("insertInto", "db.t") in calls


# ------------------------------- P1 @run 方言归一与发现顺序（SYNTAX §1/§4.1）

class TestRunDialectAliases(object):

    def _by_name(self, text):
        return dict((v.name, v) for v in vsql.compile_text(text, "a.vsql").var_defs)

    def test_alias_suffixes_normalised(self):
        by = self._by_name("--@var {\n"
                           "--@run_sparksql A <- 'select 1'\n"
                           "--@run_postgres B <- 'select 1'\n"
                           "--@run_postgresql C <- 'select 1'\n"
                           "--}\nselect 1;\n")
        assert by["A"].dialect == "spark"
        assert by["B"].dialect == "pg"
        assert by["C"].dialect == "pg"

    def test_five_canonical_suffixes_still_work(self):
        by = self._by_name("--@var {\n"
                           "--@run_sqlite A <- 'select 1'\n"
                           "--@run_pg B <- 'select 1'\n"
                           "--@run_mysql C <- 'select 1'\n"
                           "--@run_oracle D <- 'select 1'\n"
                           "--@run_spark E <- 'select 1'\n"
                           "--}\nselect 1;\n")
        assert [by[k].dialect for k in "ABCDE"] == [
            "sqlite", "pg", "mysql", "oracle", "spark"]

    def test_unknown_suffix_reports_e_run_dialect(self):
        with pytest.raises(Exception) as ei:
            self._by_name("--@var {\n--@run_sqlserver X <- 'q'\n--}\nselect 1;\n")
        assert "E_RUN_DIALECT" in str(ei.value)

    def test_config_discovery_order(self):
        import os
        import tempfile
        from vools.sql.vsql.project import read_project_yaml
        d = tempfile.mkdtemp(prefix="vsql_cfg_")
        with open(os.path.join(d, "project.yaml"), "w", encoding="utf-8") as f:
            f.write("dialect: sqlite\n")
        custom = os.path.join(d, "custom.yaml")
        with open(custom, "w", encoding="utf-8") as f:
            f.write("dialect: postgres\n")
        assert read_project_yaml(d)["dialect"] == "sqlite"
        # --config 优先于 project.yaml；别名归一 postgres → pg
        assert read_project_yaml(d, custom)["dialect"] == "pg"
        # --config 指向不存在文件时回落到 project.yaml
        assert read_project_yaml(d, os.path.join(d, "nope.yaml"))["dialect"] == "sqlite"
