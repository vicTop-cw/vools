# -*- coding: utf-8 -*-
"""v2 语法对齐（vsql-mbt）：S5 统一终结符 ``--}`` / S6 ``@block``。

真源：../vsql-mbt/PLAN_DAG_MODES_20261201.md + docs/GRAMMAR_NOTES.md。
本仓范围：docs/PLAN_vsql_align_mbt_v2_20261202.md P1（S5/S6）。

Python 3.6 兼容：不用 f-string / 海象 / dataclasses。
"""
import pytest

from vools.sql.vsql.errors import ParseError, Unsupported
from vools.sql.vsql.parser import compile_text


def _job(text):
    return compile_text(text, path="<text>")


# ------------------------------------------------------------ S5 统一终结符

class TestS5UnifiedTerminator(object):

    def test_dash_brace_closes_loop(self):
        job = _job("--@loop mon_loop(DSS) {\nselect 1;\n--}\n")
        assert len(job.nodes) == 1
        node = job.nodes[0]
        assert node.name == "mon_loop"
        assert node.var == "DSS"
        assert len(node.body) == 1
        assert node.body[0].text.strip() == "select 1;"

    def test_classic_brace_still_works(self):
        job = _job("--@loop mon_loop(DSS) {\nselect 1;\n}\n")
        assert len(job.nodes[0].body) == 1
        assert job.nodes[0].body[0].text.strip() == "select 1;"

    def test_dash_brace_closes_var_block(self):
        job = _job("--@var {\nDT <- '2026-11-28'\n--}\nselect 1;\n")
        assert [v.name for v in job.var_defs] == ["DT"]
        assert job.var_defs[0].value == "2026-11-28"
        assert len(job.nodes) == 1

    def test_inline_tail_before_dash_brace(self):
        job = _job("--@loop l1(X) {\nselect 1; --}\nselect 2;\n")
        assert job.nodes[0].body[0].text.strip() == "select 1;"

    def test_inline_var_block_with_dash_brace(self):
        job = _job("--@var { A <- 'x' --}\nselect 1;\n")
        assert job.var_defs[0].name == "A"
        assert job.var_defs[0].value == "x"

    def test_var_entry_and_terminator_on_same_line(self):
        job = _job("--@var {\nA <- 'x' --}\nselect 1;\n")
        assert job.var_defs[0].name == "A"
        assert len(job.nodes) == 1

    def test_unmatched_dash_brace_is_error(self):
        with pytest.raises(ParseError):
            _job("select 1;\n--}\n")


# ------------------------------------------------------------ S6 @block

class TestS6Block(object):

    def test_block_is_one_named_segment(self):
        job = _job("--@block prep {\nset a=1;\nset b=2;\n--}\nselect 1;\n")
        assert len(job.nodes) == 2
        seg = job.nodes[0]
        assert seg.is_block is True
        assert seg.name == "prep"
        # 块体多语句合并为一个段（原子），不拆成两段
        assert "set a=1" in seg.text
        assert "set b=2" in seg.text
        assert job.nodes[1].is_block is False

    def test_inline_block(self):
        job = _job("--@block prep { set a=1; set b=2; --}\nselect 1;\n")
        assert job.nodes[0].is_block is True
        assert job.nodes[0].name == "prep"
        assert "set a=1" in job.nodes[0].text

    def test_block_requires_valid_name(self):
        with pytest.raises(ParseError):
            _job("--@block {\nselect 1;\n--}\n")
        with pytest.raises(ParseError):
            _job("--@block 1bad {\nselect 1;\n--}\n")

    def test_block_rejects_nested(self):
        with pytest.raises((ParseError, Unsupported)):
            _job("--@block a {\n--@block b {\n--}\n--}\n")

    def test_block_rejects_annotations_in_body(self):
        with pytest.raises((ParseError, Unsupported)):
            _job("--@block a {\n--@check need=1\n--}\n")
        with pytest.raises((ParseError, Unsupported)):
            _job("--@block a {\n--@loop l(X) {\n--}\n--}\n")

    def test_block_unclosed_is_error(self):
        with pytest.raises(ParseError):
            _job("--@block a {\nselect 1;\n")

    def test_block_with_classic_brace_too(self):
        job = _job("--@block prep {\nset a=1;\n}\nselect 1;\n")
        assert job.nodes[0].is_block is True
