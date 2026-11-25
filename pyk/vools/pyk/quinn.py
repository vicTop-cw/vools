# -*- coding: utf-8 -*-
"""vools.pyk.quinn — MrPowers/quinn 常用 API 的零依赖复刻（A/B/C 组）。

随 vools-pyk 一起分发到 p3（Spark 2.4.3 / Python 3.6），不 import 第三方 quinn，
不新增依赖；Column 类型扩展（D 组）由 patch.py 挂载。

分组：
- A DataFrame Validations: validate_presence_of_columns /
  validate_absence_of_columns / validate_schema
- B Column 函数: single_space / remove_all_whitespace / anti_trim /
  remove_non_word_characters / multi_equals / exists / forall
- C Transformations: snake_case_col_names / sort_columns / column_to_list /
  two_columns_to_dictionary / to_list_of_dictionaries

py3.6 兼容：禁 f-string / walrus / dataclasses；pyspark 以容错方式导入，
纯 DataFrame 校验/转换函数在没有 pyspark 的机器上仍可使用（传普通对象即可）。
"""
from __future__ import absolute_import

import functools
import operator
import re

try:
    from pyspark.sql import functions as F
except ImportError:                                      # pragma: no cover
    F = None

__all__ = [
    # A. validations
    "validate_presence_of_columns",
    "validate_absence_of_columns",
    "validate_schema",
    # B. column functions
    "single_space",
    "remove_all_whitespace",
    "anti_trim",
    "remove_non_word_characters",
    "multi_equals",
    "exists",
    "forall",
    # C. transformations
    "snake_case_col_names",
    "sort_columns",
    "column_to_list",
    "two_columns_to_dictionary",
    "to_list_of_dictionaries",
]


def _require_f():
    """返回 pyspark.sql.functions；缺失时给明确错误（Linkis 禁 sys.exit）。"""
    if F is None:
        raise ImportError(
            "vools.pyk.quinn 的 Column 函数需要 pyspark；请在 pyk/spark 环境运行")
    return F


def _as_col(value):
    """字符串列名 -> Column；已是 Column 则原样返回（Mock/无 spark 时透传）。"""
    if isinstance(value, str) and F is not None:
        return F.col(value)
    return value


# ---------------------------------------------------------------- A. Validations

def validate_presence_of_columns(df, col_list):
    """df 缺 col_list 中任一列则抛 ValueError。"""
    columns = list(getattr(df, "columns", []) or [])
    missing = [c for c in col_list if c not in columns]
    if missing:
        raise ValueError("The dataframe is missing the following columns: %s"
                         % ", ".join([str(c) for c in missing]))
    return None


def validate_absence_of_columns(df, col_list):
    """df 含 col_list 中任一列则抛 ValueError。"""
    columns = list(getattr(df, "columns", []) or [])
    present = [c for c in col_list if c in columns]
    if present:
        raise ValueError("The dataframe should not contain the following columns: %s"
                         % ", ".join([str(c) for c in present]))
    return None


def validate_schema(df, required_schema):
    """按字段名 + 类型匹配；nullable 不参与判定（与 quinn 一致）。

    required_schema 可传 StructType 或 StructField 列表。
    """
    fields = getattr(required_schema, "fields", required_schema)
    actual = {}
    schema = getattr(df, "schema", None)
    for field in getattr(schema, "fields", []):
        actual[field.name] = field.dataType

    missing = []
    mismatched = []
    for field in fields:
        if field.name not in actual:
            missing.append(field.name)
        elif actual[field.name] != field.dataType:
            mismatched.append(field.name)
    if missing:
        raise ValueError("The dataframe is missing the following columns: %s"
                         % ", ".join([str(c) for c in missing]))
    if mismatched:
        raise ValueError("The dataframe has incorrect types for columns: %s"
                         % ", ".join([str(c) for c in mismatched]))
    return None


# ---------------------------------------------------------------- B. Column 函数

def single_space(col):
    """把连续空白压成单个空格。"""
    f = _require_f()
    return f.regexp_replace(col, "\\s+", " ")


def remove_all_whitespace(col):
    """去掉所有空白。"""
    f = _require_f()
    return f.regexp_replace(col, "\\s+", "")


def anti_trim(col):
    """只去内部空白，保留首尾空白。"""
    f = _require_f()
    return f.regexp_replace(col, "(?<=\\S)\\s+(?=\\S)", "")


def remove_non_word_characters(col):
    """去掉所有非单词字符。"""
    f = _require_f()
    return f.regexp_replace(col, "[^\\w]", "")


def multi_equals(value):
    """返回闭包：所有传入列都等于 value 时为 True。"""
    def _apply(*cols):
        if not cols:
            return _require_f().lit(True)
        comparisons = [c == value for c in cols]
        return functools.reduce(operator.and_, comparisons)
    return _apply


def _higher_order(name, func, col):
    """exists / forall 的统一实现。

    优先调用引擎原生高阶函数（pyspark 3.1+）；2.4 用 SQL 高阶函数表达式
    （exists(array, x -> pred)）兜底；再不行退回普通 Python UDF。
    """
    f = _require_f()
    native = getattr(f, name, None)
    if native is not None:
        try:
            return native(col, func)
        except Exception:
            pass                                  # 2.4 或 callable 形态不支持，走 SQL

    probe = "__quinn_element__"
    try:
        col_sql = col._jc.expr().sql()
        pred_sql = func(f.col(probe))._jc.expr().sql()
        for token in ("`" + probe + "`", probe):
            pred_sql = pred_sql.replace(token, "x")
        return f.expr("%s(%s, x -> %s)" % (name, col_sql, pred_sql))
    except Exception:
        def _truthy(value):
            try:
                return bool(value)
            except Exception:
                raise ValueError(
                    "exists/forall 的 func 需为 Column 谓词或可对标量求值的 Python 谓词")

        if name == "exists":
            def _reduce(values):
                if values is None:
                    return None
                return any([_truthy(func(v)) for v in values])
        else:
            def _reduce(values):
                if values is None:
                    return None
                return all([_truthy(func(v)) for v in values])
        return f.udf(_reduce, "boolean")(col)


def exists(func):
    """数组列任一元素满足 func(func 接收元素 Column 返回谓词 Column)。"""
    def _apply(col):
        return _higher_order("exists", func, col)
    return _apply


def forall(func):
    """数组列所有元素都满足 func。"""
    def _apply(col):
        return _higher_order("forall", func, col)
    return _apply


# ---------------------------------------------------------------- C. Transformations

_SNAKE_UPPER = re.compile(r"([A-Z]+)([A-Z][a-z])")
_SNAKE_LOWER = re.compile(r"([a-z\d])([A-Z])")
_SNAKE_PUNCT = re.compile(r"[^0-9A-Za-z]+")


def _snake_case(name):
    text = _SNAKE_UPPER.sub(r"\1_\2", str(name))
    text = _SNAKE_LOWER.sub(r"\1_\2", text)
    return _SNAKE_PUNCT.sub("_", text).strip("_").lower()


def snake_case_col_names(df):
    """把列名转成 snake_case，顺序不变。"""
    names = [_snake_case(c) for c in df.columns]
    if hasattr(df, "toDF"):
        return df.toDF(*names)
    return df.select([_as_col(c).alias(n) for c, n in zip(df.columns, names)])


def sort_columns(df, order):
    """按列名字母序重排列；order 取 'asc' / 'desc'。"""
    direction = str(order).lower()
    if direction not in ("asc", "desc"):
        raise ValueError("sort_columns order must be 'asc' or 'desc', got: %s" % order)
    names = sorted(list(df.columns), reverse=(direction == "desc"))
    return df.select(*[_as_col(n) for n in names])


def column_to_list(df, col):
    """取一列的值为 Python list。"""
    return [row[0] for row in df.select(_as_col(col)).collect()]


def two_columns_to_dictionary(df, key, val):
    """两列转 dict（重复 key 以最后一行为准）。"""
    pairs = [(row[0], row[1]) for row in
             df.select(_as_col(key), _as_col(val)).collect()]
    return dict(pairs)


def to_list_of_dictionaries(df):
    """DataFrame 转 list[dict]。"""
    return [row.asDict() for row in df.collect()]
