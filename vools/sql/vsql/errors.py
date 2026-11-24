# -*- coding: utf-8 -*-
"""vools.sql.vsql.errors — vsql 异常族。

搬迁自 Clip 真源 D:/work/Clip/Jump/common/vsql.py（2026-11-24 W2，计划 §3-W2），
异常语义与真源一致；runtime 侧异常（RunRejected 等）仍留在 runtime.py（原样保留）。
"""
__all__ = [
    "VsqlError", "ParseError", "MissingVar", "CheckFailed", "Unsupported",
]


class VsqlError(Exception):
    pass


class ParseError(VsqlError):
    pass


class MissingVar(VsqlError):
    pass


class CheckFailed(VsqlError):
    pass


class Unsupported(VsqlError):
    pass
