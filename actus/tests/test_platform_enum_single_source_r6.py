# -*- coding: utf-8 -*-
"""platform 枚举单一真源对齐回归（T0r4.2 / r6）。

锁定三者逐项相等：
  1. 实现层真源：actus/vools/actus/constants.py::PLATFORMS
  2. 契约镜像：actus/contracts/action.schema.json 的 properties.platform.oneOf
     两处 enum（单值形态 + 数组 items 形态）
  3. 文档镜像：actus/docs/47-platform-constants.md 的 constants 段（Python 声明 + 表格）

任何一处单方面增删平台值都会被本文件锁住。
"""
import ast
import json
import os
import re

from vools.actus.constants import PLATFORMS

_ACTUS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SCHEMA_PATH = os.path.join(_ACTUS_ROOT, "contracts", "action.schema.json")
_DOCS47_PATH = os.path.join(_ACTUS_ROOT, "docs", "47-platform-constants.md")

with open(_SCHEMA_PATH, "r", encoding="utf-8") as _f:
    SCHEMA = json.load(_f)


def _schema_enums():
    """提取 schema platform 两处 enum。"""
    one_of = SCHEMA["properties"]["platform"]["oneOf"]
    single = next(o for o in one_of if o.get("type") == "string")["enum"]
    items = next(o for o in one_of if o.get("type") == "array")["items"]["enum"]
    return single, items


def _docs47_text():
    assert os.path.isfile(_DOCS47_PATH), (
        "docs/47 constants 段落地页缺失：%s" % _DOCS47_PATH
    )
    with open(_DOCS47_PATH, "r", encoding="utf-8") as f:
        return f.read()


def _docs47_python_decl():
    """解析 docs/47 代码块里的 PLATFORMS 元组。"""
    m = re.search(r"PLATFORMS\s*=\s*(\([^)]*\))", _docs47_text(), re.S)
    assert m, "docs/47 constants 段缺少 PLATFORMS = (...) 声明"
    return list(ast.literal_eval(m.group(1)))


def _docs47_table():
    """解析 docs/47 constants 段序号表格中的平台值。"""
    return re.findall(
        r"^\|\s*\d+\s*\|\s*`([a-z0-9_]+)`\s*\|", _docs47_text(), re.M
    )


# ---------------------------------------------------------- 真源本身


def test_impl_source_is_eight_values():
    """实现层真源恰为 8 值，含此前分裂的三个值。"""
    assert len(PLATFORMS) == 8
    assert list(PLATFORMS) == [
        "desktop", "web", "macos", "harmonyos", "linux", "windows", "wsl", "android",
    ]
    assert {"windows", "wsl", "android"}.issubset(set(PLATFORMS))


# ---------------------------------------------------------- 三者两两对齐


def test_schema_single_enum_equals_impl():
    single, _ = _schema_enums()
    assert single == list(PLATFORMS)


def test_schema_array_items_enum_equals_impl():
    _, items = _schema_enums()
    assert items == list(PLATFORMS)


def test_docs47_python_decl_equals_impl():
    assert _docs47_python_decl() == list(PLATFORMS)


def test_docs47_table_equals_impl():
    assert _docs47_table() == list(PLATFORMS)


def test_three_way_single_source_lock():
    """总锁：schema 两处 == docs 两处 == 实现真源。"""
    single, items = _schema_enums()
    expected = list(PLATFORMS)
    assert single == expected
    assert items == expected
    assert _docs47_python_decl() == expected
    assert _docs47_table() == expected


# ---------------------------------------------------------- 引用关系与封闭性


def test_schema_description_names_both_references():
    """schema 描述同时注明真源 constants.py 与镜像 docs/47。"""
    desc = SCHEMA["properties"]["platform"]["description"]
    assert "constants.py" in desc
    assert "docs/47" in desc


def test_docs47_names_impl_and_schema():
    """docs/47 声明真源来自 constants.py，并注明 schema 镜像引用。"""
    text = _docs47_text()
    assert "constants.py" in text
    assert "action.schema.json" in text


def test_unknown_value_in_no_source():
    """枚举封闭性：未知值不得出现在任何一处。"""
    for source in (
        list(PLATFORMS), _schema_enums()[0], _schema_enums()[1],
        _docs47_python_decl(), _docs47_table(),
    ):
        assert "quantumos" not in source
