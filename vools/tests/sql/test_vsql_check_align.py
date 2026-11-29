# -*- coding: utf-8 -*-
"""vsql check 注解对齐 Clip 2026-11-28 单测（vsql-align S9a/T0.5.1）。

覆盖计划 §6 判据：--@check / --@depgate / --@resgate / --@check result /
result=off 全部可解析；冲突组合必须 ParseError。

INTENTIONAL_DIFFS（对 Clip 真源的有意偏差登记，R2/R3 裁决）：
1. 文件位置（R2）：计划原文写 tests/sql/，该目录已被 py3.6 全量门禁排除
   且混有第四路未提交资产，故本文件改放 vools/tests/sql/。
2. Runtime._check_one 期望日比较（S3/T0.2.1）：真源以 str(want)[:10] 与
   yyyy-MM-dd 折算日比较；depgate 退回路径传入 yyyymmdd 时恒不等，
   fresh 表会被误判 stale，违背"退回 _check_one 保证可单测"意图。
   本仓统一去掉 - 后按 yyyymmdd 比较（兼容两种传入格式）。
"""
import ast
import inspect
import os

import pytest

from vools.sql import vsql
from vools.sql.vsql.errors import ParseError


def _first_check_seg(text):
    job = vsql.compile_text(text)
    for n in job.nodes:
        if getattr(n, "check", False):
            return n
    raise AssertionError("no segment with check in: %r" % text)


# ==================== 判据：五种形式全部可解析 ====================

def test_t051_check_plain_is_meta():
    seg = _first_check_seg("--@check\nselect 1 from db.a ;\n")
    assert seg.check_mode == "meta"
    assert seg.check_opts["mode"] == "meta"


def test_t051_depgate_alias_is_meta():
    seg = _first_check_seg("--@depgate\nselect 1 from db.a ;\n")
    assert seg.check_mode == "meta"
    o = seg.check_opts
    assert o["mode"] == "meta" and o["min"] is None and o["max"] is None


def test_t051_resgate_min_is_result():
    seg = _first_check_seg("--@resgate min=1\nselect 1 ;\n")
    assert seg.check_mode == "result"
    assert seg.check_opts["min"] == 1


def test_t051_check_result_expect_is_result():
    seg = _first_check_seg("--@check result expect=>0\nselect 1 ;\n")
    assert seg.check_mode == "result"
    assert seg.check_opts["expect"] == ">0"


def test_t051_depgate_result_off_is_false():
    seg = _first_check_seg("--@depgate result=off\nselect 1 ;\n")
    assert seg.check_mode == "meta"
    assert seg.check_opts["result"] is False


def test_t051_check_result_on_and_max():
    seg = _first_check_seg("--@resgate result=on max=5\nselect 1 ;\n")
    assert seg.check_mode == "result"
    assert seg.check_opts["result"] is True
    assert seg.check_opts["max"] == 5


# ==================== 冲突：必须 ParseError ====================

def test_t051_conflict_skip_with_assert():
    with pytest.raises(ParseError):
        vsql.compile_text("--@check skip assert\nselect 1 ;\n")


def test_t051_conflict_result_with_wait():
    with pytest.raises(ParseError):
        vsql.compile_text("--@check result wait(interval=1,timeout=2)\n"
                          "select 1 ;\n")


def test_t051_conflict_min_not_int():
    with pytest.raises(ParseError):
        vsql.compile_text("--@check min=x\nselect 1 ;\n")


def test_t051_conflict_rule_with_result():
    with pytest.raises(ParseError):
        vsql.compile_text("--@check rule=k result\nselect 1 ;\n")


def test_t051_conflict_skip_with_expect():
    with pytest.raises(ParseError):
        vsql.compile_text("--@check skip expect=>0\nselect 1 ;\n")


# ==================== py3.6 守卫 ====================

def test_t051_module_no_fstring_walrus():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "test_vsql_check_align.py"), "r",
              encoding="utf-8") as f:
        src = f.read()
    tree = ast.parse(src)
    named_expr = getattr(ast, "NamedExpr", None)   # py3.6 无 walrus 节点类型
    joined_str = getattr(ast, "JoinedStr", None)
    for node in ast.walk(tree):
        if joined_str is not None and isinstance(node, joined_str):
            raise AssertionError("f-string at line %d" % node.lineno)
        if named_expr is not None and isinstance(node, named_expr):
            raise AssertionError("walrus at line %d" % node.lineno)
