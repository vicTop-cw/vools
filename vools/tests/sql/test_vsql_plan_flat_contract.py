# -*- coding: utf-8 -*-
"""T0.5.1 裁决 B：plan.json 产出侧 §7 扁平契约自洽 + round-trip 判据。

判据（主理人 R3 修正）：产出字段集与真源 SYNTAX §7 顶层
`version/template/vars/loops/checks/statements/saves/segments` 逐项对照
（self-consistency）+ `compile_text → job_to_plan → plan_to_job` 后
`emit_sql` 逐字一致；mbt golden 逐字段对拍按可达性 ratchet 放 T0.6.1，
不作本叶硬判据。

Python 3.6 兼容：不用 f-string / 海象 / dataclasses。
"""
import json

from vools.sql import vsql
from vools.sql.vsql import plan as vplan


_NOOP = lambda m: None


def _rt():
    return vsql.Runtime(run_date="20261113", log=_NOOP)


def _job(text):
    return vsql.compile_text(text, "flat.vsql")


# ---------------------------------------------------------------- 顶层契约

TOP_KEYS = {"version", "template", "vars", "loops", "checks",
            "statements", "saves", "segments"}
# 加性键（模板路径/根、顶层 --@dep、loop 父链/顺序）不属真源必填集，
# 读取方按 §7「忽略未知键」消费。
ADDITIVE_KEYS = {"template_path", "template_root", "deps"}


def test_top_level_matches_syntax7():
    p = vplan.job_to_plan(_job("SELECT 1;\n"))
    assert TOP_KEYS.issubset(set(p.keys()))
    assert p["version"] == 1
    # 换轨：不再产出 v1 的 src/base_dir/source/nodes[]
    for old in ("src", "base_dir", "source", "nodes"):
        assert old not in p, old
    assert set(p.keys()) <= TOP_KEYS | ADDITIVE_KEYS


def test_template_is_source_text():
    text = "--@sql s\nSELECT '${X}';\n"
    p = vplan.job_to_plan(_job(text))
    assert p["template"] == text


# ---------------------------------------------------------------- 子结构契约

def test_vars_shape():
    p = vplan.job_to_plan(_job(
        "--@var { A <- 'x' ; B <~ 'f.sql' ; }\n"
        "SELECT '${A}';\n"))
    by_name = dict((v["name"], v) for v in p["vars"])
    assert by_name["A"]["kind"] == "str"
    assert by_name["A"]["value"] == "x"
    assert by_name["A"]["line"] >= 1
    assert by_name["B"]["kind"] == "file"


def test_loops_paren_shape():
    p = vplan.job_to_plan(_job(
        "--@var { D <- '1,2' ; }\n"
        "--@loop L(D, '|') {\nSELECT '${D}';\n--}\n"))
    loop = p["loops"][0]
    assert loop["name"] == "L"
    assert loop["var"] == "D"
    assert loop["sep"] == "|"
    assert "line" in loop and "end_line" in loop
    assert loop["mode"] in ("static", "dynamic")
    assert loop["parent"] is None


def test_segments_shape_and_semantic_key():
    p = vplan.job_to_plan(_job(
        "--@sql s1\n--@transform py:m.f\n--@sink pg:t mode=append\n"
        "--@dialect pg\nSELECT 1;\n"))
    seg = p["segments"][0]
    assert seg["key"] == "s1"                  # §5.3 真源命名
    assert seg["transforms"] == ["py:m.f"]
    assert seg["sinks"] == ["pg:t mode=append"]
    assert seg["dialect"] == "pg"
    assert "kind" in seg and "line" in seg and "loop" in seg


def test_statements_shape():
    p = vplan.job_to_plan(_job(
        "--@sql s\nSELECT * FROM db.t WHERE ds='1';\n"
        "SELECT 2;\n"))
    stmts = p["statements"]
    assert len(stmts) == 2
    for s in stmts:
        assert set(("line", "deps", "partitions", "full_table_scan", "text")) \
            <= set(s.keys())
        assert isinstance(s["deps"], list)
        assert isinstance(s["partitions"], list)
        assert isinstance(s["full_table_scan"], bool)
    assert "db.t" in stmts[0]["deps"]


def test_checks_and_saves_shape():
    p = vplan.job_to_plan(_job(
        "--@check need=1\n--@save '/tmp/x_flat.sql'\nSELECT 1;\n"))
    assert p["checks"][0]["key"] == "flat.vsql#1"
    assert p["checks"][0]["mode"] in (None, "meta", "assert")
    assert p["saves"][0]["key"] == "flat.vsql#1"
    assert p["saves"][0]["mode"] == "file"


# ---------------------------------------------------------------- round-trip

def test_roundtrip_emit_sql_identical_simple():
    text = ("--@var { A <- 'x' ; D <- '1,2' ; }\n"
            "--@sql s\nSELECT * FROM db.t WHERE ds='${A}';\n"
            "--@loop L(D) {\nSELECT '${D}';\n--}\n")
    job = _job(text)
    p = json.loads(json.dumps(vplan.job_to_plan(job)))
    restored = vplan.plan_to_job(p)
    assert restored.emit_sql(_rt()) == job.emit_sql(_rt())


def test_roundtrip_emit_sql_identical_full_modifiers():
    text = ("--@sql s\n--@transform py:m.f\n--@sink pg:t mode=append\n"
            "--@dialect pg\n--@check need=1\n"
            "SELECT * FROM db.t WHERE ds='1';\n"
            "--@sql s2\nSELECT 2;\n")
    job = _job(text)
    p = json.loads(json.dumps(vplan.job_to_plan(job)))
    restored = vplan.plan_to_job(p)
    assert restored.emit_sql(_rt()) == job.emit_sql(_rt())


def test_roundtrip_preserves_loop_membership():
    text = ("--@var { D <- '1,2' ; }\n"
            "--@loop L(D) {\n--@sql inner\nSELECT '${D}';\n--}\n")
    job = _job(text)
    p = json.loads(json.dumps(vplan.job_to_plan(job)))
    restored = vplan.plan_to_job(p)
    seg = restored.nodes[0].body[0]
    assert seg.loops == [("L", "D")]
    assert seg.name == "inner"
    assert restored.emit_sql(_rt()) == job.emit_sql(_rt())


# ---------------------------------------------------------------- 旧 plan 装载零回归

def test_old_v1_plan_still_loads():
    old = {
        "version": 1,
        "src": "old.vsql", "base_dir": "", "source": "SELECT 1;\n",
        "vars": [],
        "nodes": [{"kind": "segment", "name": None, "line": 1,
                   "text": "SELECT 1;\n", "check": False,
                   "check_mode": None, "check_opts": {}, "save": None,
                   "loops": [], "transforms": [], "sinks": [],
                   "dialect": None, "after": []}],
    }
    job = vplan.plan_to_job(old)
    assert job.emit_sql(_rt()) == "SELECT 1;\n"


def test_bad_version_still_rejected():
    p = vplan.job_to_plan(_job("SELECT 1;\n"))
    p["version"] = 2
    try:
        vplan.plan_to_job(p)
    except vplan.PlanError:
        pass
    else:
        raise AssertionError("version != 1 必须被拒绝")
