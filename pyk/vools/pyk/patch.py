"""
pyk.patch - 把 pyk 的扩展方法挂到原生 pyspark 类型上

支持挂载目标:
- pyspark.sql.DataFrame
- pyspark.sql.SparkSession
- pyspark.sql.Column (quinn D 组扩展，2026-11-25)

用法:
    from vools.pyk import install_patch
    install_patch()
    df.unique_by(...)  # DataFrame 上现在有了 pyk 的 unique_by
"""

from __future__ import absolute_import

__all__ = ["install_patch", "PATCHED"]

# 记录已 patch 的方法名, 幂等去重用
PATCHED = set()


def install_patch():
    """幂等地把 pyk 扩展方法挂到 pyspark 原生类型。

    Returns:
        None
    """
    try:
        from pyspark.sql import DataFrame, SparkSession, Column
    except ImportError as e:
        raise ImportError("pyk.patch 需要 pyspark: {}".format(e))

    _patch_column(Column)
    _patch_dataframe(DataFrame)
    _patch_spark_session(SparkSession)
    return None


def _functions():
    """延迟取 pyspark.sql.functions（仅在 D 组方法被调用时需要）。"""
    from pyspark.sql import functions as F
    return F


def _is_falsy(col):
    f = _functions()
    return col.isNull() | (col == f.lit(False))


def _is_truthy(col):
    return ~_is_falsy(col)


def _is_null_or_blank(col):
    f = _functions()
    return col.isNull() | (f.trim(col.cast("string")) == "")


def _is_not_in(col, values):
    return ~col.isin(list(values or []))


def _null_between(col, lower, upper):
    """区间判断；lower/upper 为 None 表示该侧不设界。"""
    f = _functions()

    def _bound(value):
        if value is None:
            return f.lit(None)
        if hasattr(value, "_jc"):                  # 已是 Column
            return value
        return f.lit(value)

    low = _bound(lower)
    high = _bound(upper)
    return (low.isNull() | (col >= low)) & (high.isNull() | (col <= high))


def _transform(self, func):
    """链式 DataFrame 转换（pyspark 3.0 原生已有，2.4 由本补丁提供）。"""
    return func(self)


def _create_df(self, data, schema=None):
    """SparkSession.createDataFrame 的简写。"""
    if schema is None:
        return self.createDataFrame(data)
    return self.createDataFrame(data, schema)


def _patch_column(cls):
    """挂 quinn D 组方法到 Column（幂等，保留原生同名方法）。"""
    mappings = {
        "isFalsy": _is_falsy,
        "isTruthy": _is_truthy,
        "isNullOrBlank": _is_null_or_blank,
        "isNotIn": _is_not_in,
        "nullBetween": _null_between,
    }
    for name, func in mappings.items():
        if name not in PATCHED and not hasattr(cls, name):
            setattr(cls, name, func)
            PATCHED.add(name)


def _patch_dataframe(cls):
    """挂方法到 DataFrame。"""
    from . import df as _df

    mappings = {
        # (方法名, 函数)
        "unique_by": _df.unique_by,
        "showEx": _df.show_ex,
        "selectEx": _df.select_ex,
        "groupingSets": _df.grouping_sets,
        "orderCols": _df.order_cols,
        "toList": _df.to_list,
        "chunk_df": _df.chunk_df,
        "insert": _df.insert,
        "push": _df.push,
        "to_excel": _df.to_excel,
        "to_parquet": _df.to_parquet,
        "with_flag_field": _df.with_flag_field,
        "get_missing_dates": _df.get_missing_dates,
        "transform": _transform,
    }
    for name, func in mappings.items():
        if name not in PATCHED and not hasattr(cls, name):
            setattr(cls, name, func)
            PATCHED.add(name)


def _patch_spark_session(cls):
    """挂方法到 SparkSession。"""
    from . import core as _core

    mappings = {
        "get_run_ds": _core.get_run_ds,
        "show_": _core.show_,
        "create_df": _create_df,
    }
    for name, func in mappings.items():
        if name not in PATCHED and not hasattr(cls, name):
            setattr(cls, name, func)
            PATCHED.add(name)