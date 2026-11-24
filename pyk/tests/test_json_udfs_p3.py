# -*- coding: utf-8 -*-
"""p3 JSON UDF 注册调用验证（T0.6.2 / A6.1，mock Spark 口径）。

无真集群：sys.modules 注入假 pyspark，MockSpark 记录注册轨迹并执行
简化 SQL 投影；真机注册 / spark.sql 返回列标记待验，不伪造集群成功。
运行口径：cd pyk && python -m pytest tests/test_json_udfs_p3.py
（py3.6 判据走清 env runner）
"""
import ast
import json as _json
import os
import re
import sys
import types

import pytest

from vools.pyk import json_udfs as ju


class FakeDF(object):
    def __init__(self, columns, rows):
        self.columns = columns
        self.rows = rows

    def collect(self):
        return self.rows


class MockSpark(object):
    """记录注册轨迹；sql() 只对 select json_<fn>(j...) 形态做投影。"""

    def __init__(self):
        self.udf = self
        self.registered = {}
        self.sql_log = []

    def register(self, name, fn):
        self.registered[name] = fn

    @staticmethod
    def _split_projections(text):
        """只在括号/引号外按逗号切分 select 投影。"""
        parts, buf, depth, quote = [], [], 0, None
        for ch in text:
            if quote:
                buf.append(ch)
                if ch == quote:
                    quote = None
                continue
            if ch in ("'", '"'):
                quote = ch
                buf.append(ch)
            elif ch == "(":
                depth += 1
                buf.append(ch)
            elif ch == ")":
                depth -= 1
                buf.append(ch)
            elif ch == "," and depth == 0:
                parts.append("".join(buf).strip())
                buf = []
            else:
                buf.append(ch)
        if buf:
            parts.append("".join(buf).strip())
        return parts

    def sql(self, query):
        self.sql_log.append(query)
        parts = self._split_projections(
            query.split("select", 1)[-1].split("from")[0])
        columns, values = [], []
        row = _json.loads(_json.dumps(_SAMPLE))
        for part in parts:
            m = re.match(r"json_(\w+)\(\s*j\s*(?:,\s*'([^']*)')?\s*\)"
                         r"(?:\s+as\s+(\w+))?", part, re.I)
            assert m, "unsupported mock sql projection: " + part
            name, path, alias = m.group(1), m.group(2), m.group(3)
            fn = self.registered["json_" + name]
            value = fn(row) if path is None else fn(row, path)
            columns.append(alias or ("json_" + name))
            values.append(value)
        return FakeDF(columns, [values])


_SAMPLE = {"a": {"b": 2}, "arr": [1, 2], "flag": True, "nil": None,
           "s": "text"}


@pytest.fixture
def mock_spark(monkeypatch):
    """假 pyspark.functions.udf 返回可直接调用的包装器。"""
    mod = types.ModuleType("pyspark")
    sql = types.ModuleType("pyspark.sql")
    funcs = types.ModuleType("pyspark.sql.functions")
    types_mod = types.ModuleType("pyspark.sql.types")

    def fake_udf(fn, ret_type):
        def wrapper(*args):
            return fn(*args)
        wrapper._return_type = ret_type
        return wrapper

    funcs.udf = fake_udf
    for name in ("ArrayType", "StringType", "BooleanType", "IntegerType",
                 "LongType"):
        setattr(types_mod, name, type(name, (), {}))
    types_mod.ArrayType = lambda inner: ("array", inner)
    monkeypatch.setitem(sys.modules, "pyspark", mod)
    monkeypatch.setitem(sys.modules, "pyspark.sql", sql)
    monkeypatch.setitem(sys.modules, "pyspark.sql.functions", funcs)
    monkeypatch.setitem(sys.modules, "pyspark.sql.types", types_mod)
    return MockSpark()


# ==================== A6.1 注册后 spark.sql 返回预期列 ====================

def test_a6_1_register_then_sql_columns(mock_spark):
    mapping = ju.register_all(mock_spark)
    assert set(mock_spark.registered.keys()) == set(ju._UDF_NAMES)
    assert all(name.startswith("json_") for name in mapping)

    df = mock_spark.sql(
        "select json_paths(j) as paths, json_leaf_keys(j) as leaves, "
        "json_top_keys(j) as tops, json_get(j, 'a.b') as v, "
        "json_has(j, 'a.b') as has_v, json_type(j, 'arr') as typ, "
        "json_arr_size(j, 'arr') as size from t")
    assert df.columns == ["paths", "leaves", "tops", "v", "has_v",
                          "typ", "size"]
    row = df.collect()[0]
    assert row[0] == ["a", "a.b", "arr", "flag", "nil", "s"]
    assert row[1] == ["a.b", "arr", "flag", "nil", "s"]
    assert row[2] == ["a", "arr", "flag", "nil", "s"]
    assert row[3] == "2" and row[4] is True
    assert row[5] == "array" and row[6] == 2


def test_a6_1_registration_trajectory(mock_spark, monkeypatch):
    """注册动作经 vools.spark.udf.register_udfs 一次委托完成。"""
    from vools.spark import udf as spark_udf
    calls = []
    real = spark_udf.register_udfs

    def spy(spark, mapping):
        calls.append((spark, list(mapping.keys())))
        return real(spark, mapping)

    monkeypatch.setattr(spark_udf, "register_udfs", spy)
    ju.register_all(mock_spark)
    assert len(calls) == 1 and calls[0][0] is mock_spark
    assert set(calls[0][1]) == set(ju._UDF_NAMES)
    assert len(mock_spark.sql_log) == 0      # 注册阶段不发 SQL


# ==================== py3.6 兼容守卫（getattr 降级，弹回#1 沿用） ====================

def _assert_py36_safe_source(src, label):
    tree = ast.parse(src, label)
    named_expr = getattr(ast, "NamedExpr", None)
    for node in ast.walk(tree):
        assert not isinstance(node, ast.JoinedStr), \
            label + ": f-string not allowed (py3.6)"
        if named_expr is not None:
            assert not isinstance(node, named_expr), \
                label + ": walrus not allowed (py3.6)"


def test_py36_safe_p3_test_module():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "test_json_udfs_p3.py"),
              "r", encoding="utf-8") as f:
        _assert_py36_safe_source(f.read(), "test_json_udfs_p3.py")
