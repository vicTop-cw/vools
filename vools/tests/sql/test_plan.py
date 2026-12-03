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
    # SYNTAX §7 工程级扁平契约（裁决 B：不再产出 src/nodes）
    for key in ("template", "vars", "loops", "checks",
                "statements", "saves", "segments"):
        assert key in plan
    assert "src" not in plan and "nodes" not in plan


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


# ==================== vsql-align S8/T0.4.2：resgate/depgate round-trip ====================

def test_t042_roundtrip_depgate_and_resgate_new_fields():
    """plan.json round-trip 保留 resgate/depgate 新字段（S8/T0.4.2 判据）。

    --@depgate need=... → check_mode=meta + need 保留；
    --@resgate min=1 max=99 result=on → check_mode=result + min/max/result 保留；
    version 恒 1（只增字段不升 version）。
    """
    src = ("--@depgate need=20261128\n"
           "insert overwrite table db.a select * from db.src ;\n"
           "--@resgate min=1 max=99 result=on\n"
           "insert overwrite table db.b select 1 ;\n")
    job = vsql.compile_text(src)
    plan = vplan.job_to_plan(job)
    plan2 = json.loads(json.dumps(plan, ensure_ascii=False))
    job2 = vplan.plan_to_job(plan2)

    segs = [n for n in job2.nodes if getattr(n, "check", False)]
    assert len(segs) == 2
    s1, s2 = segs
    # --@depgate 等价 --@check（mode=meta），need= 原样保留
    assert s1.check_mode == "meta"
    assert s1.check_opts.get("need") == "20261128"
    # --@resgate → mode=result，min/max/result 三键原样保留（int/bool 类型不变）
    assert s2.check_mode == "result"
    o = s2.check_opts
    assert o.get("min") == 1 and o.get("max") == 99
    assert o.get("result") is True
    # v1：只增字段不升 version
    assert plan2["version"] == 1


def test_t042_roundtrip_result_off_and_check_alias():
    """--@check result=off 与 --@check result 两种写法 round-trip 后语义一致。"""
    src = ("--@check result=off\n"
           "select * from db.c ;\n"
           "--@check result\n"
           "select * from db.d ;\n")
    job = vsql.compile_text(src)
    plan2 = json.loads(json.dumps(vplan.job_to_plan(job), ensure_ascii=False))
    job2 = vplan.plan_to_job(plan2)
    segs = [n for n in job2.nodes if getattr(n, "check", False)]
    assert len(segs) == 2
    off, on = segs
    # result=off → mode=meta（depgate 默认）+ result=False
    assert off.check_mode == "meta"
    assert off.check_opts.get("result") is False
    # --@check result → mode=result
    assert on.check_mode == "result"
    assert on.check_opts.get("result") is None


def test_t042_plan_schema_md_documents_new_fields():
    """plan_schema.md 已记载 result 枚举与 min/max/result 键（S7+S8 一致性）。"""
    pkg_dir = os.path.dirname(inspect.getfile(vplan))
    with open(os.path.join(pkg_dir, "plan_schema.md"), "r",
              encoding="utf-8") as f:
        content = f.read()
    for token in ("`result`", "`min`", "`max`", "depgate", "resgate",
                  "不升 version"):
        assert token in content, token
