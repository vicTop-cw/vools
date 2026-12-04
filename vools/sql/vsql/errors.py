# -*- coding: utf-8 -*-
"""vools.sql.vsql.errors — vsql 异常族。

搬迁自 Clip 真源 D:/work/Clip/Jump/common/vsql.py（2026-11-24 W2，计划 §3-W2），
异常语义与真源一致；runtime 侧异常（RunRejected 等）仍留在 runtime.py（原样保留）。
"""
__all__ = [
    "VsqlError", "ParseError", "MissingVar", "CheckFailed", "Unsupported",
    "DateUnbound", "DateExprError",
]


class VsqlError(Exception):
    pass


class ParseError(VsqlError):
    pass


class MissingVar(VsqlError):
    """未绑定变量。strict 渲染（SYNTAX §3.1）下 `E_VAR_UNDEFINED`——码名对齐
    SYNTAX §3.1 正文（§6 码表暂缺该行，见计划 §9-D10）；异常类名沿用 Clip/HANDOFF。"""
    code = "E_VAR_UNDEFINED"


class CheckFailed(VsqlError):
    pass


class Unsupported(VsqlError):
    pass


class DateUnbound(VsqlError):
    """SYNTAX §6 `E_DATE_UNBOUND`：strict 下用 run_date* 日期占位符却未显式绑定
    `run_date <- run_date`（执行层拒绝该模板）。"""
    code = "E_DATE_UNBOUND"


class DateExprError(VsqlError):
    """SYNTAX §6 `E_DATE_EXPR`：strict 下日期表达式非法（如 w/d 越界）或无法落地
    （渲染后仍残留 run_date* 占位符）。"""
    code = "E_DATE_EXPR"
