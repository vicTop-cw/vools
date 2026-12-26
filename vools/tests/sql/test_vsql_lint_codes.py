# -*- coding: utf-8 -*-
"""SYNTAX §6 静态检查码：本批补齐 error 码的正反例成对单测。

真源：vsql-mbt/SYNTAX/vsql_syntax.md §6（24 码表）。
parser 硬错保持 error 级、fail-closed 不改；lint 另给结构化 finding。
2026-12-16 R201：未知 sink 端点降为 W_SINK_UNKNOWN_ENDPOINT（warning）。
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
    ("E_TRANSFORM_PARAM", "--@transform py:m.f\nselect 1;\n"),
    ("E_DANGLING_MODIFIER", "--@sql s\nselect 1;\n"),
])
def test_missing_error_codes_no_false_positive(code, text):
    report = lint(compile_text(text, "a.vsql"))
    assert code not in report.codes()
    assert report.ok is True


def test_findings_carry_line_and_message():
    report = lint(_raw("--@sink bogus:t\nselect 1;\n"))
    f = [x for x in report.findings if x.code == "W_SINK_UNKNOWN_ENDPOINT"][0]
    assert f.level == "warning"
    assert f.line == 1
    assert "bogus" in f.message


def test_unknown_sink_endpoint_is_warning_not_error():
    """R201：未知端点结构化透传，lint 仅 warning，不阻断。"""
    report = lint(_raw("--@sink bogus:t\nselect 1;\n"))
    assert "W_SINK_UNKNOWN_ENDPOINT" in report.codes()
    assert "E_SINK_UNKNOWN" not in report.findings
    assert report.ok is True

@pytest.mark.parametrize("code,text", [
    ("W_DIALECT_UNSUPPORTED", "--@dialect sqlserver\nselect 1;\n"),
    ("W_MULTI_DIALECT", "--@dialect spark\n--@dialect pg\nselect 1;\n"),
    ("W_DANGEROUS", "drop table db.t;\n"),
    ("W_FULL_TABLE_SCAN", "select * from db.t;\n"),
    ("W_MISSING_ANNOTATION", "insert overwrite table db.t select 1;\n"),
    ("W_DANGLING_AFTER", "--@after a.vsql\n"),
])
def test_warning_codes_hit_and_do_not_block(code, text):
    if code == "W_MISSING_ANNOTATION":
        seg = Segment(text, 1)
        seg.name = "named_write"
        report = lint(Job("a.vsql", "", [], [seg]))
    else:
        report = lint(_raw(text))
    assert code in [f.code for f in report.findings]
    assert all(f.level == "warning" for f in report.findings
               if f.code == code)


def test_warnings_alone_do_not_block():
    assert lint(_raw("drop table db.t;\n")).ok is True


@pytest.mark.parametrize("code,text", [
    ("W_DIALECT_UNSUPPORTED", "--@dialect pg\nselect 1;\n"),
    ("W_MULTI_DIALECT", "--@dialect pg\nselect 1;\n"),
    ("W_DANGEROUS", "select 1 from db.t where ds='1';\n"),
    ("W_FULL_TABLE_SCAN", "select 1 from db.t where ds='1';\n"),
    ("W_MISSING_ANNOTATION", "select 1;\n"),
    ("W_DANGLING_AFTER", "--@after a.vsql\nselect 1;\n"),
])
def test_warning_codes_no_false_positive(code, text):
    report = lint(compile_text(text, "a.vsql"))
    assert code not in report.codes()


# ------------------------- lint: severity 生产调用链（graph.lint_severity）

def test_project_lint_severity_is_live():
    import os
    import tempfile
    from vools.sql.vsql.project import build_project
    d = tempfile.mkdtemp(prefix="vsql_lintcfg_")
    with open(os.path.join(d, "a.vsql"), "w", encoding="utf-8") as f:
        f.write("select x from dwh.dim;\n")
    with open(os.path.join(d, "project.yaml"), "w", encoding="utf-8") as f:
        f.write("lint:\n  W_UNCOVERED_DEP: error\n")
    graph = build_project(d)
    assert graph.lint_severity == [("W_UNCOVERED_DEP", "error")]
    report = graph.lint_reports[0][1]
    assert report.errors == 1 and report.warnings == 0
    # 级别按配置变，finding 条数不变（不静默增删检查项）
    plain = lint(graph.jobs[0][1])
    assert len(report.findings) == len(plain.findings)


def test_parser_hard_errors_stay_fail_closed():
    with pytest.raises(Exception) as ei:
        compile_text("--@sink pg:t mode=upsert\nselect 1;\n", "a.vsql")
    assert "E_SINK_MODE" in str(ei.value)
