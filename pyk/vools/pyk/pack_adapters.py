# -*- coding: utf-8 -*-
"""vools.pyk.pack_adapters —— Spark DataFrame 读写适配（协议核心复用 vools.data.pack）。

2026-11-26 阶段C-3（clip-api-dispatch T0.3.3；计划 §3.1『协议核心复用
vools/data/pack.py；只写 df 读写适配』）。

定位：只写 df 读写适配，不造第二套协议
--------------------------------------
本模块**只写 spark df 读写适配**。协议本身（压缩 / base64 / 切片 / meta /
链式 / 分片解包 / sha 校验）一律复用 core 的 ``vools.data.pack``：

    写侧： 文件 / 多文件 --(vools.data.pack 协议)--> [(xh, content)] --> Spark DataFrame
    读侧： Spark DataFrame --> [(xh, content)] --(vools.data.pack 解包)--> 原文件 / 多文件

因此本模块**不含**任何 ``_compress_bytes`` / ``_decode_slices`` / ``_build_batch``
之类的协议实现——那些是 core ``vools.data.pack`` 的职责（core 的 pack.py 本身
就是 Clip 真源 ``p0/compress_table.py`` 的协议搬迁件，协议与旧包 100% 兼容）。
本模块对协议侧只做「取行 / 塞行」的胶水。

与 Clip 真源（``D:/work/Clip/Jump/p0/compress_table.py``，只读，未改真源）的对应
--------------------------------------------------------------------------
真源自身 docstring 已声明「PG/spark 适配按计划归 vools-pyk」，真源的 spark 适配
面只有两个私有符号，本模块是它们的 core 化落位：

=====================  =======================  =========================================
真源符号（私有）        本模块公开名              差异
=====================  =======================  =========================================
``_has_spark()``        ``has_spark()``           无差异（返回 bool，惰性探测）
``_to_dataframe(rows)`` ``rows_to_dataframe()``   多一个**可选** spark 形参；默认 None
                                                 时行为与真源完全一致
                                                 （SparkSession.builder.getOrCreate()）
=====================  =======================  =========================================

真源的协议主体（compress / restore / compress_many / pack_* / unpack_*）
**不重写**，统一走 core ``vools.data.pack``。

py3.6 兼容：不用 f-string、不用海象；pyspark 与 vools.data.pack 全部**函数内
惰性导入**——import 本模块既不拉 pyspark，也不要求 core 已就位（pyk 保持零依赖
定位，与 pyk 其余模块的惰性约定一致）。
"""

__all__ = [
    "protocol_defaults",
    "has_spark",
    "rows_to_dataframe",
    "dataframe_to_rows",
    "pack_file_to_dataframe",
    "pack_files_to_dataframe",
    "restore_dataframe",
]

# pyspark 可用性缓存（只缓存 True：导入失败可能是环境尚未就绪，下次调用再试）。
# 与真源 compress_table._SPARK_OK 同构；测试可用 _SPARK_OK[0] = False 重置。
_SPARK_OK = [False]


# ==================== 协议默认值（转发 core 真值） ====================

def protocol_defaults():
    """协议默认参数（转发 core ``vools.data.pack`` 的真值，本模块不复制常量）。

    Returns:
        dict: {"algo": ALGO_DEFAULT, "n": N_DEFAULT, "max_bytes": MAX_BYTES_DEFAULT}
    """
    from vools.data.pack import ALGO_DEFAULT, N_DEFAULT, MAX_BYTES_DEFAULT
    return {
        "algo": ALGO_DEFAULT,
        "n": N_DEFAULT,
        "max_bytes": MAX_BYTES_DEFAULT,
    }


# ==================== Spark 惰性检测 ====================

def has_spark():
    """惰性检测 pyspark 是否可用（不抛异常；导入本模块时不触发）。"""
    if _SPARK_OK[0]:
        return True
    try:
        import pyspark  # noqa: F401
    except Exception:
        return False
    _SPARK_OK[0] = True
    return True


def _session(spark=None):
    """取 SparkSession：给了就用给的；没给就 getOrCreate（与真源 _to_dataframe 同）。"""
    if spark is not None:
        return spark
    from pyspark.sql import SparkSession
    return SparkSession.builder.getOrCreate()


# ==================== df <-> 协议行 ====================

def rows_to_dataframe(rows, spark=None):
    """``[(xh, content), ...]`` -> Spark DataFrame(schema=[xh:int, content:string])。

    与真源 ``compress_table._to_dataframe`` 的差异：多一个**可选** spark 形参
    （默认 None 时行为与真源完全一致：``SparkSession.builder.getOrCreate()``）；
    便于复用调用方已有的 session，不必新建。
    """
    try:
        from pyspark.sql.types import (
            StructType, StructField, IntegerType, StringType,
        )
    except ImportError as e:
        raise ImportError(
            "pyspark is required to build the DataFrame; "
            "install pyspark or use rows directly"
        ) from e
    schema = StructType([
        StructField("xh", IntegerType(), False),
        StructField("content", StringType(), False),
    ])
    return _session(spark).createDataFrame(list(rows), schema=schema)


def dataframe_to_rows(df):
    """Spark DataFrame -> ``[(xh, content), ...]``（按 xh 升序；content 为 None 落空串）。

    ``rows_to_dataframe`` 的逆操作。返回的 rows 可直接喂给 core
    ``vools.data.pack.unpack_rows`` / ``unpack_to_file``。
    """
    out = []
    for r in df.collect():
        xh = int(r[0])
        content = r[1]
        out.append((xh, "" if content is None else str(content)))
    out.sort(key=lambda x: x[0])
    return out


# ==================== 协议 <-> df（协议核心复用 core） ====================

def pack_file_to_dataframe(file, spark=None, **kw):
    """文件 -> ``[(xh, content)]``（core ``pack_file`` 协议）-> Spark DataFrame。

    kw 透传给 core ``vools.data.pack.pack_file`` / ``pack_bytes``
    （task / ds / note / part / n / max_bytes / algo / raises / name）。

    Returns:
        DataFrame；或 None（core ``pack_bytes`` 在 ``raises=False`` 且压缩后
        超 ``max_bytes`` 时返回 None，本模块原样透出）。
    """
    from vools.data.pack import pack_file
    rows = pack_file(file, **kw)
    if rows is None:
        return None
    return rows_to_dataframe(rows, spark=spark)


def pack_files_to_dataframe(files, batch=1, spark=None, **kw):
    """多文件 -> core ``pack_files``（链式协议）-> 第 ``batch`` 批 -> Spark DataFrame。

    与真源 ``compress_many_df`` 的语义一致：一次只 push 一批（batch 从 1 起）。

    kw 透传给 core ``vools.data.pack.pack_files``
    （n / max_b64_bytes / algo / task / ds / note / raises）。
    """
    from vools.data.pack import pack_files
    batches = pack_files(files, **kw)
    idx = int(batch)
    if idx < 1 or idx > len(batches):
        raise ValueError("batch=%d out of range 1..%d" % (idx, len(batches)))
    return rows_to_dataframe(list(batches[idx - 1]), spark=spark)


def restore_dataframe(df, target):
    """Spark DataFrame -> ``[(xh, content)]`` -> core 解包 -> 落盘。

    Args:
        df     : Spark DataFrame（列：xh:int / content:string）。
        target : 单文件协议 -> 目标**文件**路径（已存在则覆盖，父目录自动创建）；
                 链式多文件协议 -> 目标**目录**（自动创建），按 meta 的 ORIG 落多个文件。

    Returns:
        单文件协议 -> target 路径；链式多文件协议 -> 落盘路径列表
        （与 core ``vools.data.pack.unpack_to_file`` 的返回语义一致）。
    """
    from vools.data.pack import unpack_to_file
    return unpack_to_file(dataframe_to_rows(df), target)
