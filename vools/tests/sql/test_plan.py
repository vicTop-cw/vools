# -*- coding: utf-8 -*-
"""vools.sql.vsql.plan 单测（T0.2.3，验收断言 A2.5/A2.6）。

A2.5 round-trip：compile_text -> job_to_plan -> json -> plan_to_job
（含 dump_plan/load_plan 文件路径）-> emit_sql/emit_plan/deps 与原 Job 逐字一致。
A2.6：模块内无 f-string/walrus（AST 守卫）+ compileall 口径。
"""
import ast
import inspect
import json
import os

import pytest

from vools.sql import vsql
from vools.sql.vsql import plan as vplan

_NOOP_LOG = lambda m: None                  # noqa: E731

SAMPLE = """--@var {
    NAME <- 'foo' ;
    MONS <- '202601,202602' ;
}
--@sql load_month
--@save dir:'OUT'
select * from db.t where ds in (${NAME}) ;
--@loop mon_loop(MONS) {
    --@check skip
    select 1 from db.x where ds='${MONS}' ;
}
merge into db.m using db.s on db.m.k = db.s.k when matched then update set * ;
"""


def _rt():
    return vsql.Runtime(run_date="20261113", log=_NOOP_LOG)


# ==================== A2.5 round-trip ====================

def test_a2_5_roundtrip_emit_sql_identical():
    job = vsql.compile_text(SAMPLE, "sample.vsql")
    plan = vplan.job_to_plan(job)
    assert plan["version"] == 1
    job2 = vplan.plan_to_job(json.loads(json.dumps(plan)))
    rt = _rt()
    assert job.emit_sql(rt) == job2.emit_sql(rt)
    assert job.emit_plan(rt) == job2.emit_plan(rt)
    assert job.deps(rt) == job2.deps(rt)


def test_a2_5_roundtrip_via_file(tmpdir):
    job = vsql.compile_text(SAMPLE, "sample.vsql")
    path = os.path.join(str(tmpdir), "plan.json")
    vplan.dump_plan(job, path)
    job2 = vplan.load_plan(path)
    assert job.emit_sql(_rt()) == job2.emit_sql(_rt())
    # 落盘文件是合法 JSON，含 schema v1 顶层字段
    with open(path, "r", encoding="utf-8") as f:
        plan = json.load(f)
    assert plan["version"] == 1
    for key in ("src", "vars", "nodes"):
        assert key in plan


def test_a2_5_roundtrip_preserves_ir_semantics(tmpdir):
    """IR 语义逐字段保持：变量定义、段修饰符、循环结构与 loops 链。"""
    job = vsql.compile_text(SAMPLE, "sample.vsql")
    path = os.path.join(str(tmpdir), "plan.json")
    vplan.dump_plan(job, path)
    job2 = vplan.load_plan(path)
    # vars 逐字段
    assert [(v.name, v.kind, v.value, v.line) for v in job.var_defs] == \
        [(v.name, v.kind, v.value, v.line) for v in job2.var_defs]
    # 顶层节点结构与段属性
    o = [(type(n).__name__, getattr(n, "name", None)) for n in job.nodes]
    assert o == [(type(n).__name__, getattr(n, "name", None)) for n in job2.nodes]
    seg_o = [n for n in job.nodes if isinstance(n, vsql.Segment)]
    seg_r = [n for n in job2.nodes if isinstance(n, vsql.Segment)]
    assert len(seg_o) == len(seg_r)
    for a, b in zip(seg_o, seg_r):
        assert a.text == b.text
        assert a.name == b.name
        assert a.check == b.check
        assert a.check_mode == b.check_mode
        assert a.check_opts == b.check_opts
        assert a.save == b.save
        assert a.loops == b.loops
    # loop 节点逐字段
    lp_o = [n for n in job.nodes if isinstance(n, vsql.LoopNode)]
    lp_r = [n for n in job2.nodes if isinstance(n, vsql.LoopNode)]
    for a, b in zip(lp_o, lp_r):
        assert (a.name, a.var, a.sep, a.line) == (b.name, b.var, b.sep, b.line)
        assert len(a.body) == len(b.body)


def test_a2_5_reloaded_job_still_runs_checks():
    """重装载后的 Job 保留 @check 语义：注入旧时间仍抛 CheckFailed。"""
    text = ("--@check\nselect * from db.src ;\n")

    def stale_gmt(table):
        return [{"modify_time": "2020-01-01 00:00:00"}]

    rt = vsql.Runtime(run_date="20261124", get_modify_times=stale_gmt,
                      prod_today=lambda: "2026-11-24", log=_NOOP_LOG)
    job = vsql.compile_text(text, "chk.vsql")
    job2 = vplan.plan_to_job(vplan.job_to_plan(job))
    for j in (job, job2):
        with pytest.raises(vsql.CheckFailed):
            j.run(rt=rt)


def test_a2_5_schema_validation_fail_closed():
    with pytest.raises(vplan.PlanError):
        vplan.plan_to_job({"version": 2, "src": "x", "vars": [], "nodes": []})
    with pytest.raises(vplan.PlanError):
        vplan.plan_to_job({"src": "x", "vars": [], "nodes": []})     # 缺 version
    with pytest.raises(vplan.PlanError):
        vplan.plan_to_job({"version": 1, "vars": [], "nodes": []})   # 缺 src
    with pytest.raises(vplan.PlanError):
        vplan.plan_to_job({"version": 1, "src": "x", "vars": [],
                           "nodes": [{"payload": 1}]})               # 缺 kind
    with pytest.raises(vplan.PlanError):
        vplan.plan_to_job({"version": 1, "src": "x", "vars": [],
                           "nodes": [{"kind": "future", "body": []}]})  # 未知 kind


# ==================== A2.6 py3.6 兼容守卫 ====================

def _assert_py36_safe_source(src, label):
    """py3.6 兼容守卫：禁 f-string（ast.JoinedStr）与 walrus。

    ast.NamedExpr 自 py3.8 才存在：getattr 取不到时跳过 walrus 断言
    （py3.6 语法层 walrus 本就是 SyntaxError，覆盖严格等价）。
    """
    tree = ast.parse(src, label)
    named_expr = getattr(ast, "NamedExpr", None)
    for node in ast.walk(tree):
        assert not isinstance(node, ast.JoinedStr), \
            label + ": f-string not allowed (py3.6)"
        if named_expr is not None:
            assert not isinstance(node, named_expr), \
                label + ": walrus not allowed (py3.6)"


def test_a2_6_plan_module_no_fstring_walrus():
    src = inspect.getsource(vplan)
    _assert_py36_safe_source(src, "plan.py")


def test_a2_6_plan_test_module_no_fstring_walrus():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "test_plan.py"), "r", encoding="utf-8") as f:
        _assert_py36_safe_source(f.read(), "test_plan.py")


def test_a2_6_plan_schema_md_exists_and_pins_v1():
    pkg_dir = os.path.dirname(inspect.getfile(vplan))
    md = os.path.join(pkg_dir, "plan_schema.md")
    assert os.path.isfile(md)
    with open(md, "r", encoding="utf-8") as f:
        content = f.read()
    assert "v1" in content and "version" in content
    for field in ("version", "src", "base_dir", "vars", "nodes"):
        assert "`%s`" % field in content, field
