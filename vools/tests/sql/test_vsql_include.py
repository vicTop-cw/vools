# -*- coding: utf-8 -*-
"""SYNTAX §4.6 `--@include` 片段内联 + §4.13 `--@dep` 顶层声明。

真源：vsql-mbt/SYNTAX/vsql_syntax.md §4.6 / §4.13 / §5。
本仓只实现，不复制语法定义。Python 3.6 兼容：不用 f-string / 海象。
"""
import json
import os
import tempfile

import pytest

from vools.sql.vsql import plan as vplan
from vools.sql.vsql.errors import ParseError, VsqlError
from vools.sql.vsql.parser import compile_text
from vools.sql.vsql.project import build_dag


def _rt():
    from vools.sql.vsql import Runtime
    return Runtime(run_date="20261113", log=lambda m: None)


def _tmp():
    # 不用 pytest tmpdir fixture（宿主 shim 在 py3.6 下破坏该 fixture）。
    return tempfile.mkdtemp(prefix="vsql_include_")


def _write(d, name, text):
    p = os.path.join(d, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    return p


class TestInclude(object):

    def test_include_inlines_fragment_with_variable_substitution(self):
        d = _tmp()
        _write(d, "frag.sql", "select * from db.t where ds='${NAME}';\n")
        text = ("--@var { NAME <- '20261128' ; }\n"
                "--@include 'frag.sql'\n"
                "--@sql s\n"
                "select 1;\n")
        job = compile_text(text, os.path.join(d, "a.vsql"))
        seg = job.nodes[0]
        assert seg.includes == ["frag.sql"]
        assert seg.name == "s"                 # include 不兼任段名
        out = job.emit_sql(_rt())
        assert "20261128" in out               # 片段变量在统一 render 期替换
        assert "--@include" not in out

    def test_include_unknown_annotation_passthrough(self):
        d = _tmp()
        _write(d, "frag.sql", "--@mystery note\nselect 2;\n")
        job = compile_text("--@include frag.sql\nselect 1;\n",
                           os.path.join(d, "a.vsql"))
        assert "--@mystery note" in job.emit_sql(_rt())

    def test_include_empty_path_rejected(self):
        with pytest.raises(ParseError) as ei:
            compile_text("--@include\nselect 1;\n", "a.vsql")
        assert "E_INCLUDE_EMPTY" in str(ei.value)

    def test_include_missing_file_reports_e_sql_no_file(self):
        job = compile_text("--@include nope.sql\nselect 1;\n",
                           os.path.join(_tmp(), "a.vsql"))
        with pytest.raises(VsqlError) as ei:
            job.emit_sql(_rt())
        assert "E_SQL_NO_FILE" in str(ei.value)

    def test_include_survives_plan_roundtrip(self):
        d = _tmp()
        _write(d, "frag.sql", "select 1;\n")
        job = compile_text("--@include frag.sql\nselect 2;\n",
                           os.path.join(d, "a.vsql"))
        plan = json.loads(json.dumps(vplan.job_to_plan(job)))
        assert plan["segments"][0]["includes"] == ["frag.sql"]
        assert vplan.plan_to_job(plan).nodes[0].includes == ["frag.sql"]


class TestDepDeclaration(object):

    def test_dep_is_structured_not_a_modifier(self):
        job = compile_text("--@dep db.src_a\n--@dep db.src_b\nselect 1;\n", "a.vsql")
        assert [x["raw"] for x in job.dep_decls] == ["db.src_a", "db.src_b"]
        assert job.nodes[0].afters == []           # 与 --@after 明确区分

    def test_dep_enters_gate_list_without_dag_edges(self):
        job = compile_text("--@dep db.src\n--@sql s\nselect 1;\n", "a.vsql")
        graph = build_dag([("a.vsql", job)])
        assert graph.dep_gates == [{"file": "a.vsql", "dep": "db.src", "line": 1}]
        assert len(graph.nodes) == 1
        assert graph.nodes[0].deps == []          # §4.13：不建边

    def test_after_still_builds_edge(self):
        a = compile_text("--@sql s\nselect 1;\n", "a.vsql")
        b = compile_text("--@after a.vsql#s\nselect 2;\n", "b.vsql")
        graph = build_dag([("a.vsql", a), ("b.vsql", b)])
        assert graph.nodes[1].deps == ["a.vsql#1"]

    def test_dep_survives_plan_roundtrip(self):
        plan = json.loads(json.dumps(vplan.job_to_plan(
            compile_text("--@dep db.src\nselect 1;\n", "a.vsql"))))
        assert plan["deps"][0]["raw"] == "db.src"
        assert vplan.plan_to_job(plan).dep_decls == plan["deps"]
        assert "nodes" not in plan and "src" not in plan

    def test_dep_empty_rejected(self):
        with pytest.raises(ParseError) as ei:
            compile_text("--@dep\nselect 1;\n", "a.vsql")
        assert "E_DEP_EMPTY" in str(ei.value)
