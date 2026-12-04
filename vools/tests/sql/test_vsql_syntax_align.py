# -*- coding: utf-8 -*-
"""SYNTAX 对齐回归锁（真源：`vsql-mbt/SYNTAX/vsql_syntax.md`）。

本轮（vools 侧对齐 SYNTAX/HANDOFF_20261203）：
- G2 `${<表达式>}` 归一：日期表达式 `${run_date-1}` 不得漏 `$`（Clip 对齐）。
- G4 `@run` canonical = 条目右值 `NAME <- @run 'sql'`。
- G3 日期 lint 码 `E_DATE_UNBOUND` / `E_DATE_EXPR` / `W_DATE_WITHOUT_BIND`。
py3.6 兼容。
"""
import pytest

from vools.sql.vsql import Runtime, compile_text, lint
from vools.sql.vsql.errors import ParseError


def _codes(text):
    return lint(compile_text(text, path="<t>")).codes()


class TestG2DollarExprNormalize(object):
    """G2：`${<非纯标识符>}` 归一为 `{…}` 交 formatEx 计算（Clip 对齐）。"""

    def test_dollar_date_expr_computed(self):
        rt = Runtime(run_date="20261203")
        assert rt.render("'${run_date-1}'", {}) == "'20261202'"
        assert rt.render("'${run_month-1&1}'", {}) == "'20261101'"

    def test_unbound_plain_ident_still_passthrough(self):
        rt = Runtime(run_date="20261203")
        assert rt.render("'${NOPE}'", {}) == "'${NOPE}'"

    def test_escape_still_wins(self):
        rt = Runtime(run_date="20261203")
        assert rt.render("'$${run_date-1}'", {}) == "'${run_date-1}'"


class TestG4RunEntryForm(object):
    """G4：`@run` canonical = 条目右值 `NAME <- @run[X] 'sql'`（SYNTAX §4.1）。"""

    def test_entry_right_bare(self):
        j = compile_text("--@var {\nR <- @run 'select 1'\n--}\nselect '${R}';\n", path="<t>")
        v = j.var_defs[0]
        assert (v.name, v.kind, v.run_form, v.expr) == ("R", "run", "sql", False)

    def test_entry_right_pg(self):
        j = compile_text("--@var {\nR <- @run_pg 'select 1'\n--}\nselect 1;\n", path="<t>")
        v = j.var_defs[0]
        assert (v.kind, v.dialect, v.run_form) == ("run", "pg", "sql")

    def test_entry_right_file(self):
        j = compile_text("--@var {\nR <- @run_pg <~ 'f.sql'\n--}\nselect 1;\n", path="<t>")
        v = j.var_defs[0]
        assert (v.kind, v.dialect, v.run_form) == ("run_file", "pg", "file")

    def test_entry_right_unknown_suffix_errors(self):
        with pytest.raises(ParseError):
            compile_text("--@var {\nR <- @run_sqlserver 'select 1'\n--}\nselect 1;\n", path="<t>")

    def test_legacy_line_form_still_ok(self):
        j = compile_text("--@var {\n--@run R <- 'select 1'\n--}\nselect 1;\n", path="<t>")
        assert j.var_defs[0].kind == "run"


class TestG3DateWithoutBind(object):
    """G3：`run_date*` 日期占位符未显式绑定 → lint W_DATE_WITHOUT_BIND（SYNTAX §6）。"""

    def test_warns_when_unbound(self):
        assert "W_DATE_WITHOUT_BIND" in _codes("select '${run_date-1}' from db.t;\n")

    def test_no_warn_when_bound(self):
        codes = _codes("--@var {\nrun_date <- run_date\n--}\nselect '${run_date-1}';\n")
        assert "W_DATE_WITHOUT_BIND" not in codes

    def test_no_warn_without_date_ph(self):
        assert "W_DATE_WITHOUT_BIND" not in _codes("select '${X}' from db.t;\n")
