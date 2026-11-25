# -*- coding: utf-8 -*-
"""vools.universal_compress：Clip 真源 ``common/universal_compress.py`` 薄适配。

(xh, content) CSV 打包协议；命名、签名、默认值逐项对齐真源，算法实现全部
可选转发 :mod:`vools.rhop.compress`（rhop 子包提供），本模块零算法——
rhop 缺失时抛带安装提示的 ``ImportError``（fail-closed，不做本地兜底实现）。
"""
__all__ = [
    "ALGO_DEFAULT", "N_DEFAULT", "MAX_BYTES_DEFAULT",
    "read_meta", "compress_bytes", "restore_bytes", "compress_file",
    "restore_file", "unpack_files", "pack_bytes",
]

ALGO_DEFAULT = "lzma"
N_DEFAULT = 1024
MAX_BYTES_DEFAULT = 8 * 1024 * 1024

_INSTALL_HINT = (
    "vools.universal_compress 需要 rhop 子包（vools.rhop.compress）提供压缩"
    "算法实现；请安装 rhop（如 pip install rhop-vools）后重试"
)


def _rc():
    """定位 vools.rhop.compress **模块**；缺失时抛带安装提示的 ImportError。

    用 import_module 而非 ``from vools.rhop import compress``：rhop 包
    ``__init__`` 会把同名 function 占据 ``compress`` 属性，from-import
    的属性回退会拿到 function 而非算法模块。拿到后再做 duck-typing 校验，
    任一环节不满足都 fail-closed。
    """
    import importlib
    try:
        compress = importlib.import_module("vools.rhop.compress")
    except (ImportError, AttributeError):
        raise ImportError(_INSTALL_HINT)
    if not hasattr(compress, "read_meta"):
        # 可 import 但不是预期的压缩算法模块（如被同名函数占位）
        raise ImportError(_INSTALL_HINT)
    return compress


def read_meta(s):
    """meta 行 'k1=v1;k2=v2;...' -> dict（与真源逐参对齐）。"""
    return _rc().read_meta(s)


def compress_bytes(raw, algo="lzma", raises=True):
    """原始二进制 -> [(xh, content)]（xh=0 是 meta 行）；转发。"""
    return _rc().compress_bytes(raw, algo=algo, raises=raises)


def restore_bytes(csv_rows, target, raises=True):
    """[(xh, content)] -> 还原二进制到 target；转发。"""
    return _rc().restore_bytes(csv_rows, target=target, raises=raises)


def compress_file(file, N=None, MaxRows=50000, max_bytes=MAX_BYTES_DEFAULT,
                  algo="lzma", raises=True):
    """文件压缩：读二进制 -> 压缩 -> base64 -> 按 N 切分 [(xh, content)]；转发。"""
    return _rc().compress_file(file, N=N, MaxRows=MaxRows,
                               max_bytes=max_bytes, algo=algo, raises=raises)


def restore_file(csv_file, target, raises=True):
    """CSV（或 [(xh, content)] 行）还原文件，覆盖写 target；转发。"""
    return _rc().restore_file(csv_file, target=target, raises=raises)


def unpack_files(paths, target, meta_out=None):
    """一个或多个 [xh,content] 附件还原成 target；转发。"""
    return _rc().unpack_files(paths, target, meta_out=meta_out)


def pack_bytes(raw, name, task="", ds="", note="", part="1/1",
               n=N_DEFAULT, max_bytes=MAX_BYTES_DEFAULT, algo=ALGO_DEFAULT,
               raises=True):
    """二进制 -> [(xh, content)]；meta 行在 xh=0；转发。"""
    return _rc().pack_bytes(raw, name, task=task, ds=ds, note=note,
                            part=part, n=n, max_bytes=max_bytes,
                            algo=algo, raises=raises)
