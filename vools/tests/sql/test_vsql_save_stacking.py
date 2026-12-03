# -*- coding: utf-8 -*-
"""SYNTAX §4.7 `@save`：裸路径兼容形态 + 堆叠合法（单条只产一文件）。

真源：vsql-mbt/SYNTAX/vsql_syntax.md §4.7（裁决 C：按真源补齐，不视为污染）。
Python 3.6 兼容：不用 f-string / 海象。
"""
import json
import os
import tempfile

import pytest

from vools.sql.vsql import plan as vplan
from vools.sql.vsql.errors import ParseError
from vools.sql.vsql.parser import compile_text


def _rt():
    from vools.sql.vsql import Runtime
    return Runtime(run_date="20261113", log=lambda m: None)


def _tmp():
    # 不用 pytest tmpdir fixture（宿主 shim 在 py3.6 下破坏该 fixture）。
    return tempfile.mkdtemp(prefix="vsql_save_")


class TestSaveForms(object):

    def test_dir_form_one_file_per_segment(self):
        d = _tmp()
        job = compile_text("--@sql s\n--@save dir:'%s'\nselect 1;\n" % d, "a.vsql")
        assert job.nodes[0].save == ("dir", d)
        assert job.nodes[0].saves == [("dir", d)]
        job.run(_rt(), dry_run=True)
        assert os.path.isfile(os.path.join(d, "s.sql"))

    def test_quoted_full_path(self):
        target = os.path.join(_tmp(), "f.sql")
        job = compile_text("--@save '%s'\nselect 1;\n" % target, "a.vsql")
        assert job.nodes[0].saves == [("file", target)]
        job.run(_rt(), dry_run=True)
        assert os.path.isfile(target)

    def test_bare_path_compat_form(self):
        target = os.path.join(_tmp(), "bare.sql")
        job = compile_text("--@save %s\nselect 1;\n" % target, "a.vsql")
        assert job.nodes[0].saves == [("file", target)]
        job.run(_rt(), dry_run=True)
        assert os.path.isfile(target)

    def test_stacking_produces_multiple_files(self):
        d = _tmp()
        a = os.path.join(d, "a.sql")
        b = os.path.join(d, "b.sql")
        c = os.path.join(d, "s.sql")           # dir: 自动命名 <段名>.sql
        text = ("--@sql s\n--@save '%s'\n--@save '%s'\n--@save dir:'%s'\n"
                "select 1;\n" % (a, b, d))
        job = compile_text(text, "a.vsql")
        assert len(job.nodes[0].saves) == 3     # 不再单值覆盖
        assert job.nodes[0].save == ("file", a) # 兼容视图保留首条
        job.run(_rt(), dry_run=True)
        assert all(os.path.isfile(p) for p in (a, b, c))

    def test_empty_and_syntax_errors(self):
        with pytest.raises(ParseError) as ei:
            compile_text("--@save\nselect 1;\n", "a.vsql")
        assert "E_SAVE_EMPTY" in str(ei.value)
        with pytest.raises(ParseError) as ei:
            compile_text("--@save dir:OUT\nselect 1;\n", "a.vsql")
        assert "E_SAVE_SYNTAX" in str(ei.value)
        with pytest.raises(ParseError) as ei:
            compile_text("--@save fullpath\nselect 1;\n", "a.vsql")
        assert "E_SAVE_SYNTAX" in str(ei.value)

    def test_loop_save_path_must_carry_loop_var(self):
        d = _tmp()
        base = os.path.join(d, "a.vsql")
        with pytest.raises(ParseError):
            compile_text("--@var { D <- '1,2' ; }\n"
                         "--@loop L(D) {\n--@save '%s'\nselect 1;\n--}\n"
                         % os.path.join(d, "fixed.sql"), base)
        ok = compile_text("--@var { D <- '1,2' ; }\n"
                          "--@loop L(D) {\n--@save '%s'\nselect 1;\n--}\n"
                          % os.path.join(d, "out_${D}.sql"), base)
        ok.run(_rt(), dry_run=True)
        assert os.path.isfile(os.path.join(d, "out_1.sql"))
        assert os.path.isfile(os.path.join(d, "out_2.sql"))

    def test_stacking_survives_plan_roundtrip(self):
        d = _tmp()
        a = os.path.join(d, "a.sql")
        b = os.path.join(d, "b.sql")
        plan = json.loads(json.dumps(vplan.job_to_plan(compile_text(
            "--@save '%s'\n--@save '%s'\nselect 1;\n" % (a, b), "a.vsql"))))
        assert plan["saves"] == [
            {"key": "a.vsql#1", "mode": "file", "target": a, "line": 3},
            {"key": "a.vsql#1", "mode": "file", "target": b, "line": 3}]
        assert vplan.plan_to_job(plan).nodes[0].saves == [("file", a), ("file", b)]
