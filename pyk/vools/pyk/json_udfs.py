# -*- coding: utf-8 -*-
"""json_udfs —— JSON 字段展开工具箱（纯 Python 核心 + 复用注册中心）。

真源（只读对照，路径见计划 §W6）纯函数层原样搬迁；
UDF 注册不再自己实现样板，统一改走 vools.spark.udf.register_udfs。
路径/部署信息不落代码：无生产路径字面量。

SQL 用法（p3 注册后）：
    from vools.pyk.json_udfs import register_all
    register_all(spark)
    select json_paths(j), json_get(j, 'a.b') from t
"""
from __future__ import absolute_import

import json
import os

SEP = "."
SEP_TAG = "\u0001"        # json_paths_str 的分隔符，SQL 侧用 split(x, '\u0001') 还原
_MAX_DEPTH = 20


# ------------------------------------------------------------------ 纯 Python 核心

def loads_safe(text):
    """安全 loads；空串/非法返回 None。已是 dict/list 则原样返回。"""
    if text is None:
        return None
    if isinstance(text, (dict, list)):
        return text
    if isinstance(text, bytes):
        try:
            text = text.decode("utf-8", "replace")
        except Exception:
            return None
    if not isinstance(text, str):
        try:
            text = str(text)
        except Exception:
            return None
    text = text.strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except Exception:
        return None


def _has_nested(v):
    """v 里是否还含对象/数组（决定它算不算叶子）。数组套数组也算嵌套。"""
    if isinstance(v, dict):
        return True
    if isinstance(v, (list, tuple)):
        for it in v:
            if isinstance(it, (dict, list, tuple)):
                return True
    return False


def _walk(obj, prefix, out, seen, leaves_only, depth):
    if depth > _MAX_DEPTH:
        return
    if isinstance(obj, dict):
        for k in obj.keys():
            p = (prefix + SEP + str(k)) if prefix else str(k)
            v = obj[k]
            is_leaf = not _has_nested(v)
            if (not leaves_only) or is_leaf:
                if p not in seen:
                    seen[p] = 1
                    out.append(p)
            if _has_nested(v):
                _walk(v, p, out, seen, leaves_only, depth + 1)
    elif isinstance(obj, (list, tuple)):
        for it in obj:
            _walk(it, prefix, out, seen, leaves_only, depth + 1)


def paths_of(obj):
    """所有层级路径（含中间对象节点）。"""
    data = loads_safe(obj)
    if data is None:
        return None
    out = []
    _walk(data, "", out, {}, False, 0)
    return out


def leaf_keys_of(obj):
    """只返回指向标量的路径。"""
    data = loads_safe(obj)
    if data is None:
        return None
    out = []
    _walk(data, "", out, {}, True, 0)
    return out


def top_keys_of(obj):
    data = loads_safe(obj)
    if data is None:
        return None
    if isinstance(data, dict):
        return [str(k) for k in data.keys()]
    if isinstance(data, list):
        return []
    return []


def _resolve(obj, path):
    """按点路径取值，支持穿过数组。返回 (found, value)。"""
    if path is None or path == "":
        return True, obj
    cur = obj
    for seg in str(path).split(SEP):
        if isinstance(cur, dict):
            if seg not in cur:
                return False, None
            cur = cur[seg]
        elif isinstance(cur, (list, tuple)):
            got = []
            for it in cur:
                if isinstance(it, dict) and seg in it:
                    got.append(it[seg])
            if not got:
                return False, None
            cur = got
        else:
            return False, None
    return True, cur


def get_of(obj, path):
    """按点路径取值；标量转字符串，对象/数组返回紧凑 JSON。"""
    data = loads_safe(obj)
    if data is None:
        return None
    ok, val = _resolve(data, path)
    if not ok:
        return None
    if isinstance(val, (dict, list)):
        try:
            return json.dumps(val, ensure_ascii=False, separators=(",", ":"))
        except Exception:
            return None
    if isinstance(val, bool):
        return "true" if val else "false"
    return str(val)


def has_of(obj, path):
    data = loads_safe(obj)
    if data is None:
        return None
    ok, _ = _resolve(data, path)
    return bool(ok)


def type_of(obj, path):
    data = loads_safe(obj)
    if data is None:
        return None
    ok, val = _resolve(data, path)
    if not ok:
        return None
    if val is None:
        return "null"
    if isinstance(val, dict):
        return "object"
    if isinstance(val, list):
        return "array"
    if isinstance(val, bool):
        return "boolean"
    if isinstance(val, (int, float)):
        return "number"
    return "string"


def arr_size_of(obj, path):
    data = loads_safe(obj)
    if data is None:
        return None
    ok, val = _resolve(data, path)
    if not ok or not isinstance(val, list):
        return 0
    return len(val)


def _apply_series(s, fn, cache):
    """带批次内缓存的逐行计算（同一批里重复 JSON 很多时命中率很高）。"""
    out = []
    for v in s:
        if v is None:
            out.append(None)
            continue
        key = v
        if key in cache:
            out.append(cache[key])
            continue
        try:
            r = fn(v)
        except Exception:
            r = None
        cache[key] = r
        out.append(r)
    return out


def _ser(out, s):
    """pandas_udf(SCALAR) 必须返回 pandas.Series，这里统一切换。"""
    try:
        import pandas as pd
        return pd.Series(out, index=getattr(s, "index", None))
    except Exception:
        return _ser(out, s)




# --------------------------------------------------- 注册（复用 vools.spark.udf）

_UDF_NAMES = ("json_paths", "json_leaf_keys", "json_top_keys",
              "json_paths_str", "json_get", "json_has", "json_type",
              "json_arr_size")


def _paths_str(v):
    """json_paths_str：ArrayType 不可用时的分隔符串兜底。"""
    paths = paths_of(v)
    if paths is None:
        return None
    return SEP_TAG.join(paths)


def _udf_mapping():
    """惰性构造 typed UDF 映射；pyspark 只在 p3 注册时才需要。"""
    from pyspark.sql.functions import udf
    from pyspark.sql.types import ArrayType, StringType, BooleanType, IntegerType
    arr = ArrayType(StringType())
    return {
        "json_paths": udf(paths_of, arr),
        "json_leaf_keys": udf(leaf_keys_of, arr),
        "json_top_keys": udf(top_keys_of, arr),
        "json_paths_str": udf(_paths_str, StringType()),
        "json_get": udf(get_of, StringType()),
        "json_has": udf(has_of, BooleanType()),
        "json_type": udf(type_of, StringType()),
        "json_arr_size": udf(arr_size_of, IntegerType()),
    }


def register_all(spark):
    """注册全部 JSON UDF；注册样板复用 vools.spark.udf.register_udfs（A6.2）。"""
    from vools.spark.udf import register_udfs
    mapping = _udf_mapping()
    register_udfs(spark, mapping)
    return mapping


def register_plain(spark, sc=None, decos_dir=None):
    """普通 udf 版（executor 无 pyarrow 时）：同样复用 register_udfs。

    decos_dir：addPyFile 时 json_udfs.py 所在目录（缺省取本模块目录），
    与 Clip 真源 register_plain 逐参对齐。
    """
    from vools.spark.udf import register_udfs
    if decos_dir is None:
        decos_dir = os.path.dirname(os.path.abspath(__file__))
    if sc is None:
        sc = spark.sparkContext
    try:
        sc.addPyFile(os.path.join(decos_dir, "json_udfs.py"))
    except Exception:
        pass
    return register_udfs(spark, _udf_mapping())


__all__ = ["loads_safe", "paths_of", "leaf_keys_of", "top_keys_of",
           "get_of", "has_of", "type_of", "arr_size_of",
           "register_all", "register_plain", "_UDF_NAMES"]
