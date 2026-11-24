# -*- coding: utf-8 -*-
"""json_udfs 纯函数层与注册复用单测（T0.6.1 / A6.2）。

pyspark 用 sys.modules 假模块替代（本机真 3.6.8 无 pyspark 也能验证注册轨迹）。
运行口径：cd pyk && python -m pytest tests/test_json_udfs.py
（py3.6 判据走清 env runner）
"""
import ast
import json as _json
import os
import sys
import types

import pytest

from vools.pyk import json_udfs as ju


class FakeSpark(object):
    def __init__(self):
        self.registered = []


@pytest.fixture
def fake_pyspark(monkeypatch):
    """最小 pyspark.sql.functions / types 假模块。"""
    mod = types.ModuleType("pyspark")
    sql = types.ModuleType("pyspark.sql")
    funcs = types.ModuleType("pyspark.sql.functions")
    types_mod = types.ModuleType("pyspark.sql.types")

    def fake_udf(fn, ret):
        return (fn, ret)

    funcs.udf = fake_udf
    for name in ("ArrayType", "StringType", "BooleanType", "IntegerType",
                 "LongType"):
        setattr(types_mod, name, type(name, (), {}))
    types_mod.ArrayType = lambda inner: ("array", inner)
    monkeypatch.setitem(sys.modules, "pyspark", mod)
    monkeypatch.setitem(sys.modules, "pyspark.sql", sql)
    monkeypatch.setitem(sys.modules, "pyspark.sql.functions", funcs)
    monkeypatch.setitem(sys.modules, "pyspark.sql.types", types_mod)


# ==================== 纯函数层（真源语义原样搬迁） ====================

def test_paths_and_leaves():
    raw = _json.dumps({"names": {"name": "x", "age": 1},
                       "a": [{"b": 1}, {"c": 2}], "empty": {}})
    assert ju.paths_of(raw) == ["names", "names.name", "names.age",
                                "a", "a.b", "a.c", "empty"]
    assert ju.leaf_keys_of(raw) == ["names.name", "names.age", "a.b", "a.c"]
    assert ju.top_keys_of(raw) == ["names", "a", "empty"]
    assert ju.paths_of("not-json") is None
    assert ju.paths_of(None) is None
    assert ju.top_keys_of([]) == []


def test_get_has_type_arr_size():
    raw = _json.dumps({"a": {"b": 2}, "arr": [1, 2], "flag": True,
                       "nil": None, "s": "text"})
    assert ju.get_of(raw, "a.b") == "2"
    assert ju.get_of(raw, "a") == '{"b":2}'
    assert ju.get_of(raw, "missing") is None
    assert ju.has_of(raw, "arr") is True and ju.has_of(raw, "x.y") is False
    assert ju.type_of(raw, "a") == "object"
    assert ju.type_of(raw, "arr") == "array"
    assert ju.type_of(raw, "flag") == "boolean"
    assert ju.type_of(raw, "nil") == "null"
    assert ju.type_of(raw, "s") == "string"
    assert ju.arr_size_of(raw, "arr") == 2
    assert ju.arr_size_of(raw, "s") == 0


def test_no_production_path_literals():
    with open(ju.__file__, "r", encoding="utf-8") as f:
        src = f.read()
    assert "nabops" not in src and "AAAAA/decos" not in src and "/mnt/" not in src
    assert "D:/work/Clip" not in src


# ==================== A6.2 注册样板复用 vools.spark.udf ====================

def test_a6_2_register_all_delegates(fake_pyspark, monkeypatch):
    from vools.spark import udf as spark_udf
    captured = []

    def fake_register(spark, mapping):
        captured.append((spark, mapping))
        return mapping

    monkeypatch.setattr(spark_udf, "register_udfs", fake_register)
    spark = FakeSpark()
    mapping = ju.register_all(spark)
    assert len(captured) == 1
    assert captured[0][0] is spark
    assert set(mapping.keys()) == set(ju._UDF_NAMES)
    assert all(name.startswith("json_") for name in mapping)
    # 本模块不自行循环 spark.udf.register（A6.2 硬断言）
    tree = ast.parse(open(ju.__file__, encoding="utf-8").read(), "json_udfs.py")
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            assert node.func.attr != "register"


def test_a6_2_register_plain_delegates(fake_pyspark, monkeypatch):
    from vools.spark import udf as spark_udf
    calls = []

    class FakeContext(object):
        def addPyFile(self, path):
            calls.append(path)

    class FakeSparkWithCtx(FakeSpark):
        sparkContext = FakeContext()

    monkeypatch.setattr(spark_udf, "register_udfs",
                        lambda spark, mapping: calls.append(mapping))
    spark = FakeSparkWithCtx()
    ju.register_plain(spark)
    assert any(os.path.basename(str(p)) == "json_udfs.py" for p in calls
               if isinstance(p, str))
    assert any(isinstance(p, dict) and len(p) == 8 for p in calls)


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


def test_py36_safe_json_udfs_source():
    with open(ju.__file__, "r", encoding="utf-8") as f:
        _assert_py36_safe_source(f.read(), "json_udfs.py")
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "test_json_udfs.py"),
              "r", encoding="utf-8") as f:
        _assert_py36_safe_source(f.read(), "test_json_udfs.py")
