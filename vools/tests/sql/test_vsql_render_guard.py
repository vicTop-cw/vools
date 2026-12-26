# -*- coding: utf-8 -*-
"""Clip 2026-12-15 渲染闸对齐：`--@render` / render_sites / verify_rendered_sql。

判据：vools 侧保留既有 SYNTAX §3 lenient 语义；--@render 声明、
字面量保护、严格模式残留检查与 Clip 同口径。
Python 3.6 兼容：不用 f-string / 海象。
"""
import json

import pytest

from vools.sql.vsql import Runtime, compile_text
from vools.sql.vsql import plan as vplan
from vools.sql.vsql.errors import ParseError, VsqlError, MissingVar
from vools.sql.vsql.runtime import (
    RenderGuardError,
    check_render_declaration,
    format_render_plan,
    render_sites,
    verify_rendered_sql,
)


def _rt(**kw):
    kw.setdefault("run_date", "20261113")
    kw.setdefault("log", lambda m: None)
    return Runtime(**kw)


# ---------------------------------------------------------------- parser

def test_render_decl_forms_and_normalization():
    cases = [
        ("auto", "auto"),
        ("none", "none"),
        ("vars=A, B", "vars=A,B"),
    ]
    for raw, want in cases:
        job = compile_text("--@render %s\nselect '${A}';\n" % raw, "r.vsql")
        assert job.nodes[0].render_decl == want


@pytest.mark.parametrize("bad", [
    "", "on", "auto extra", "vars=", "vars=A,", "vars=1", "vars=A B",
])
def test_render_decl_invalid_forms_rejected(bad):
    with pytest.raises(ParseError):
        compile_text("--@render %s\nselect 1;\n" % bad, "r.vsql")


def test_render_decl_duplicate_rejected():
    with pytest.raises(ParseError):
        compile_text("--@render auto\n--@render none\nselect 1;\n", "r.vsql")


def test_render_decl_dangling_rejected():
    with pytest.raises(ParseError):
        compile_text("--@render none\n", "r.vsql")


def test_render_decl_is_known_annotation_for_lint():
    from vools.sql.vsql import lint
    job = compile_text("--@render none\nselect 1;\n", "r.vsql")
    assert "W_UNKNOWN_ANNOTATION" not in lint(job).codes()


# ---------------------------------------------------------------- sites

def test_render_sites_refs_and_literals():
    raw = ("select '${NAME}', '{{X}}', '$${X}', "
           "'${run_date-1}', '{4}', \"{'a':1}\"")
    sites = render_sites(raw)
    assert [(r["expr"], r["kind"]) for r in sites["refs"]] == [
        ("NAME", "variable"), ("run_date-1", "date_expr")]
    assert [l["kind"] for l in sites["literals"]] == [
        "escaped_literal", "escaped_dollar",
        "numeric_quantifier", "quoted_literal"]
    assert [l["expect"] for l in sites["literals"]] == [
        "{X}", "${X}", "{4}", "{'a':1}"]


def test_render_sites_mixed_escape_inner_ref():
    sites = render_sites("select '{{a${dt}}}'")
    assert [r["expr"] for r in sites["refs"]] == ["dt"]
    assert sites["literals"] == []


def test_render_sites_braced_dollar_keeps_braces():
    sites = render_sites("select '{{$X}}'")
    assert sites["refs"] == []
    assert sites["literals"][0]["expect"] == "{{$X}}"


def test_format_render_plan_matches_clip_shape():
    sites = render_sites("select '${NAME}';")
    line = format_render_plan(sites, "D:/tmp/sample.vsql", "s", 7)
    assert line == (
        "[render] file=sample.vsql seg=s line=7 "
        "vars=NAME@L7C9(variable) literals=-")
    lit = format_render_plan(render_sites("'{{X}}'"), "s.vsql", "s", 1)
    assert "literals={X}@L1C2(escaped_literal)" in lit


def test_check_render_declaration():
    sites = render_sites("select '${A}', '${B}';")
    assert check_render_declaration(None, sites) is None
    assert check_render_declaration("auto", sites) is None
    assert check_render_declaration("vars=A,B", sites) is None
    with pytest.raises(RenderGuardError, match="none"):
        check_render_declaration("none", sites)
    with pytest.raises(RenderGuardError, match="未声明"):
        check_render_declaration("vars=A", sites)
    with pytest.raises(RenderGuardError, match="未出现"):
        check_render_declaration("vars=A,B,C", sites)


# ---------------------------------------------------------------- runtime gate

def test_render_none_rejects_refs_end_to_end():
    job = compile_text("--@render none\nselect '${A}';\n", "r.vsql")
    with pytest.raises(VsqlError, match="--@render none"):
        job.emit_sql(_rt())


def test_render_vars_mismatch_rejects_end_to_end():
    job = compile_text("--@render vars=A\nselect '${B}';\n", "r.vsql")
    with pytest.raises(VsqlError, match="--@render vars"):
        job.emit_sql(_rt())


def test_render_vars_match_allows_lenient_passthrough():
    job = compile_text("--@render vars=A\nselect '${A}';\n", "r.vsql")
    assert "'${A}'" in job.emit_sql(_rt())


def test_render_literals_preserved_end_to_end():
    tpl = ("select '{{X}}' as a, '$${X}' as b, "
           "'{4}' as c, \"{'a':1}\" as d;\n")
    out = compile_text(tpl, "x.vsql").emit_sql(_rt())
    assert "'{X}'" in out
    assert "'${X}'" in out
    assert "'{4}'" in out
    assert "{'a':1}" in out


def test_verify_rendered_sql_literal_loss_and_leftover():
    raw = "select '${A}', '{{X}}', '{4}', '$${X}';"
    sites = render_sites(raw)
    good = "select 'foo', '{X}', '{4}', '${X}';"
    assert verify_rendered_sql(raw, good, sites, strict=True) == good

    with pytest.raises(RenderGuardError, match="字面量丢失"):
        verify_rendered_sql(raw, "select 'foo', 'WRONG', '4', '${X}';",
                            sites, strict=True)

    with pytest.raises(RenderGuardError, match="未消费模板引用"):
        verify_rendered_sql("select '${A}';", "select '${A}';", strict=True)
    # 非严格模式只做字面量检查，未绑定占位符允许原样透传
    assert verify_rendered_sql(
        "select '${A}';", "select '${A}';", strict=False) == "select '${A}';"


def test_strict_vars_rejects_unbound_on_emit():
    with pytest.raises(MissingVar):
        compile_text("select '${NOPE}';\n").emit_sql(_rt(strict_vars=True))


# ---------------------------------------------------------------- plan / emit_plan

def test_emit_plan_includes_render_dialect_transform_sink():
    tpl = ("--@dialect pg\n"
           "--@transform py:m.f\n"
           "--@sink pg:t mode=append\n"
           "select 1;\n")
    plan = compile_text(tpl, "x.vsql").emit_plan(_rt())
    assert "      [render] file=x.vsql seg=seg1 line=4 vars=- literals=-" in plan
    assert "      dialect pg" in plan
    assert "      transform py:m.f" in plan
    assert "      sink pg:t mode=append" in plan


def test_plan_roundtrip_preserves_render_decl():
    job = compile_text("--@render vars=A\nselect '${A}';\n", "r.vsql")
    plan = json.loads(json.dumps(vplan.job_to_plan(job)))
    assert plan["segments"][0]["render"] == "vars=A"
    restored = vplan.plan_to_job(plan)
    assert restored.nodes[0].render_decl == "vars=A"
    assert restored.emit_sql(_rt()) == job.emit_sql(_rt())
