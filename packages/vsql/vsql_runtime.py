# -*- coding: utf-8 -*-
"""vsql_runtime — 顶层兼容 shim（Clip vDF(use_vsql=True) 懒加载入口）。

Clip 的 monolith `vools.py` 通过
    from vsql import compile_text
    from vsql_runtime import default_runtime
加载独立包。实际实现统一维护在 `vsql/runtime.py`，本模块只做转出，
不复制逻辑，避免两套运行时漂移。
"""
from vsql.runtime import *  # noqa: F401,F403
from vsql.runtime import Runtime, default_runtime, CTX
from vsql.errors import (
    VsqlError, ParseError, MissingVar, CheckFailed, Unsupported,
    DateUnbound, DateExprError,
)

# Clip 旧名兼容（vools.errors 中为 DateUnbound / DateExprError）
DateUnboundError = DateUnbound

__all__ = [
    "Runtime", "default_runtime", "CTX",
    "strip_sql_noise", "deps_of", "writes_of", "split_statements",
    "split_cte_select", "guard_readonly",
    "render_sites", "format_render_plan", "check_render_declaration",
    "verify_rendered_sql", "assert_no_unresolved_render_refs",
    "protect_render_literals", "restore_render_literals",
    "RunRejected", "RunShapeError", "AssertShapeError", "AssertFailed",
    "RenderGuardError", "DateUnbound", "DateExprError", "DateUnboundError",
    "VsqlError", "ParseError", "MissingVar", "CheckFailed", "Unsupported",
]
