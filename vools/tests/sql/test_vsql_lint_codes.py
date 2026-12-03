# -*- coding: utf-8 -*-
"""SYNTAX §6 静态检查码：本批补齐 5 个 error 码的正反例成对单测。

真源：vsql-mbt/SYNTAX/vsql_syntax.md §6（24 码表）。
parser 硬错保持 error 级、fail-closed 不改；lint 另给结构化 finding。
Python 3.6 兼容：不用 f-string / 海象。
"""
import pytest

from vools.sql.vsql.lint import lint
from vools.sql.vsql.parser import Job, Segment, compile_text


def _raw(text):
    """绕过 parser 的结构化（这些形态在 parser 处已 fail-closed），直接构造段。"""
    return Job("a.vsql", "", [], [Segment(text, 1)])


@pytest.mark.parametrize("code,text", [
    ("E_LOOP_DANGLING", "--@loop ghost(X) {\nselect 1;\n"),
    ("E_RUN_DIALECT", "--@run_sqlserver X <- 'q'\nselect 1;\n"),
    ("E_SINK_UNKNOWN", "--@sink bogus:t\nselect 1;\n"),
    ("E_TRANSFORM_PARAM", "--@transform col=a bad=1\nselect 1;\n"),
    ("E_DANGLING_MODIFIER", "--@save '/tmp/x.sql'\n"),
])
def test_missing_error_codes_hit(code, text):
    report = lint(_raw(text))
    assert code in report.error_codes()
    assert report.ok is False


@pytest.mark.parametrize("code,text", [
    ("E_LOOP_DANGLING", "--@loop L(D) {\nselect 1;\n--}\n"),
    ("E_RUN_DIALECT", "--@var {\n--@run_pg X <- 'q'\n--}\nselect 1;\n"),
    ("E_SINK_UNKNOWN", "--@sink pg:t mode=append\nselect 1;\n"),
    ("E_TRANSFORM_PARAM", "--@transform py:m.f\nselect 1;\n"),
    ("E_DANGLING_MODIFIER", "--@sql s\nselect 1;\n"),
])
def test_missing_error_codes_no_false_positive(code, text):
    report = lint(compile_text(text, "a.vsql"))
    assert code not in report.codes()
    assert report.ok is True


def test_findings_carry_line_and_message():
    report = lint(_raw("--@sink bogus:t\nselect 1;\n"))
    f = [x for x in report.findings if x.code == "E_SINK_UNKNOWN"][0]
    assert f.level == "error"
    assert f.line == 1
    assert "bogus" in f.message
