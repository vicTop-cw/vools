# -*- coding: utf-8 -*-
"""Clip 2026-12-21 Python vsql 增量契约回归。

覆盖：run_vsql / 日期表达式 / lint_findings / loop 上限 / 脱敏模板夹具
（月份串展开、动态分区、INSERT 显式/隐式列序、sink/transform）。
Python 3.6 兼容：不用 f-string / 海象。
"""
import datetime
import os

import pytest

from vools.sql.vsql import (
    Job, Runtime, compile_file, compile_text, job_to_plan, plan_to_job,
    run_vsql,
)
from vools.sql.vsql.errors import (
    DateExprError, DateUnbound, MissingVar, VsqlError,
)

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures", "clip_20261221")
MONTH_FIXTURE = os.path.join(FIXTURES, "month_profit_wide_min.vsql")
LOAN_FIXTURE = os.path.join(FIXTURES, "loan_fact_min.vsql")


def _rt(**kw):
    kw.setdefault("run_date", "20261203")
    kw.setdefault("log", lambda m: None)
    return Runtime(**kw)


# ---------------------------------------------------------------- 公开 API

def test_star_import_exports_clip_entrypoints():
    ns = {}
    exec("from vools.sql.vsql import *", ns)
    for name in ("compile_text", "compile_file", "run_vsql", "Runtime",
                 "default_runtime", "Job", "get_months",
                 "DateUnbound", "DateExprError", "render_sites",
                 "verify_rendered_sql"):
        assert name in ns, name


def test_compile_text_vdf_header_false_contract():
    job = compile_text("select '${A}' as a;", "<vdf>")
    sql = job.emit_sql(_rt(), header=False)
    assert sql.strip() == "select '${A}' as a;"


# ---------------------------------------------------------------- 日期表达式

def test_date_expr_valid_and_invalid_forms_strict():
    rt = _rt()
    ctx = {"run_date": "20261203"}
    assert rt.render("${run_date-1}", ctx, mode="strict") == "20261202"
    assert rt.render("${run_month-1&1}", ctx, mode="strict") == "20261101"
    for expr in ("run_date_begin", "run_day_end", "run_date&3",
                 "run_week+0&0", "run_month-1&32", "run_days>0"):
        with pytest.raises(DateExprError) as ei:
            rt.render("${%s}" % expr, ctx, mode="strict")
        assert "E_DATE_EXPR" in str(ei.value)


def test_date_expr_lenient_preserves_invalid_and_week_uses_runtime_base():
    rt = _rt()
    out = rt.render("${run_date_begin}", {})
    assert "run_date_begin" in out
    assert rt.render("${run_week_begin}", {}, mode="strict") == "20261130"
    with pytest.raises(DateUnbound) as ei:
        rt.render("${run_date-1}", {}, mode="strict")
    assert "E_DATE_UNBOUND" in str(ei.value)


def test_escaped_date_expr_is_literal_under_strict():
    rt = _rt()
    out = rt.render("select $${run_date-1}, {{run_date-1}}", {}, mode="strict")
    assert out == "select ${run_date-1}, {run_date-1}"


def test_job_strict_invalid_date_and_lint_findings():
    job = compile_text("--@sql s\nselect '${run_date_begin}';\n", "bad.vsql")
    with pytest.raises(VsqlError) as ei:
        job.emit_sql(_rt(strict_vars=True), header=False)
    assert "E_DATE_EXPR" in str(ei.value)

    findings = compile_text(
        "--@sql s\nselect '${run_date-1}', '${NOPE}';\n", "lint.vsql"
    ).lint_findings()
    codes = [f[2] for f in findings]
    assert "W_DATE_WITHOUT_BIND" in codes
    assert "W_VAR_UNBOUND" in codes
    assert all(len(f) == 4 for f in findings)


# ---------------------------------------------------------------- run_vsql

def test_run_vsql_dry_run_ignores_after_and_strips_annotations():
    text = (
        "--@var { RD <- run_date ; }\n"
        "--@after not_exists.vsql#[1,2]\n"
        "--@dep db.dep_only_t\n"
        "--@sql a\n"
        "select '${RD}' as rd, '${dim_ds}' as dm "
        "from db.t_a where ds='${RD}';\n"
        "--@sql b\n"
        "select 1;\n"
    )
    out = run_vsql(text, run_date="20261130", dry_run=True, strict=True,
                   check=False, dim_ds="20261031")
    assert isinstance(out, str)
    assert "--@" not in out
    assert "-- =====" not in out
    assert "not_exists.vsql" not in out
    assert "dep_only_t" not in out
    assert "20261130" in out and "20261031" in out


def test_run_vsql_default_run_date_yesterday_and_kwargs():
    yesterday = (datetime.date.today()
                 - datetime.timedelta(days=1)).strftime("%Y%m%d")
    out = run_vsql("select '${run_date}' as rd, '${region}' as rg;",
                   dry_run=True, strict=True, region="cn")
    assert yesterday in out
    assert "'cn'" in out


def test_run_vsql_file_path_and_strict_residual():
    out = run_vsql(LOAN_FIXTURE, run_date="20261130", dim_ds="20261218",
                   dry_run=True, strict=True, check=False)
    assert "20261130" in out and "20261218" in out
    assert "demo_work.fact_account_loan_ds" in out

    with pytest.raises(MissingVar):
        run_vsql("select '${NOPE}';", run_date="20261130",
                 dry_run=True, strict=True)
    out2 = run_vsql("select '${NOPE}';", run_date="20261130",
                    dry_run=True, strict=False)
    assert "${NOPE}" in out2


def test_run_vsql_external_values_override_and_feed_dependent_vars():
    text = (
        "--@var {\n"
        "    BASE <- 'fallback' ;\n"
        "    DERIVED <- BASE ;\n"
        "}\n"
        "select '${BASE}' as base_val, '${DERIVED}' as derived_val;"
    )
    out = run_vsql(text, run_date="20261130", dry_run=True, strict=True,
                   BASE=["202611", "202612"])
    assert "'202611,202612' as base_val" in out
    assert "'202611,202612' as derived_val" in out
    assert "fallback" not in out


def test_run_vsql_external_viclist_and_none_normalization():
    class vicList(object):
        def __init__(self, items):
            self._items = items

        def __iter__(self):
            return iter(self._items)

    out = run_vsql(
        "--@var {\n    Q <- months ;\n}\n"
        "select '${months}' as m, '${Q}' as q, '${empty}' as e;",
        run_date="20261130", dry_run=True, strict=True,
        months=vicList(["202611", "202612"]), empty=None)
    assert "'202611,202612' as m" in out
    assert "'202611,202612' as q" in out
    assert "'' as e" in out


def test_run_vsql_dry_run_does_not_call_executor(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("dry_run 不应调用执行器")
    monkeypatch.setattr(Job, "_exec_one", boom)
    out = run_vsql("select 1;", run_date="20261130", dry_run=True,
                   strict=True)
    assert out.strip() == "select 1;"


def test_run_vsql_execute_passes_ctx_and_check_false(monkeypatch):
    captured = []

    def fake_exec(self, rt, ctx, seg, vals, check, dry_run, cache, log, idx,
                  sink=None):
        captured.append((rt, ctx, seg, vals, check, dry_run, cache, log, idx))
        return ("ok", 1)

    monkeypatch.setattr(Job, "_exec_one", fake_exec)
    res = run_vsql("--@sql s\nselect '${dim_ds}';\n",
                   run_date="20261130", dim_ds="20261031")
    assert res == {"executed": 1, "asserted": 0, "dry_run": 0}
    assert captured
    args = captured[0]
    assert args[1]["dim_ds"] == "20261031"
    assert args[1]["run_date"] == "20261130"
    assert args[4] is False and args[5] is False


def test_check_false_keeps_explicit_depgate_and_assert(monkeypatch):
    calls = {"check": [], "assert": [], "stmt": []}

    def fake_check(self, tables, need=None, cache=None):
        calls["check"].append(list(tables))
        return True, []

    def fake_assert(self, sql, expect=None):
        calls["assert"].append((sql, expect))
        return 1

    def fake_run(self, sql, row_expect=None):
        calls["stmt"].append((sql, row_expect))
        return None

    monkeypatch.setattr(Runtime, "check_tables", fake_check)
    monkeypatch.setattr(Runtime, "assert_value", fake_assert)
    monkeypatch.setattr(Runtime, "run_statement", fake_run)
    text = (
        "--@depgate\n--@sql dep\nselect 1 from db.dep_t;\n"
        "--@check assert expect=>0\n--@sql asrt\nselect 1;\n"
        "--@sql plain\nselect 2;\n"
    )
    res = run_vsql(text, run_date="20261130", check=False)
    assert res["executed"] == 2 and res["asserted"] == 1
    assert calls["check"] == [["db.dep_t"]]
    assert len(calls["assert"]) == 1
    assert len(calls["stmt"]) == 2   # dep + plain；assert 不执行业务


# ---------------------------------------------------------------- loop / 解析

def test_loop_limits_and_parallel_outermost():
    def loop_job(parallel):
        tail = ' parallel_work_id=""' if parallel else ""
        return compile_text(
            "--@var {\nd <- 'x';\n}\n--@loop L(d)%s {\nselect 1;\n--}\n" % tail)

    def ctx_with(job, n):
        ctx = job.eval_vars(default_runtime_for_test())
        ctx.put("d", ",".join(["d%d" % i for i in range(n)]))
        return ctx

    serial = loop_job(False)
    with pytest.raises(VsqlError, match=r"超过 100 上限"):
        serial.iterate(ctx_with(serial, 101))
    assert len(serial.iterate(ctx_with(serial, 100))) == 100

    parallel = loop_job(True)
    assert len(parallel.iterate(ctx_with(parallel, 101))) == 101
    with pytest.raises(VsqlError, match=r"超过 5000 上限"):
        parallel.iterate(ctx_with(parallel, 5001))

    with pytest.raises(VsqlError):
        compile_text("--@loop a(d) {\n--@loop b(e) parallel_work_id=\"\" {\n"
                     "select 1;\n--}\n--}\n")


def default_runtime_for_test():
    return Runtime(run_date="20261130", log=lambda m: None)


def test_block_loop_after_and_plan_roundtrip_smoke():
    text = (
        "--@after base.vsql#[1]\n"
        "--@block blk {\nselect 1;\n--}\n"
        "--@var { D <- '202601,202602' ; }\n"
        "--@loop lp(D) parallel_work_id=\"\" {\n"
        "--@resgate min=1\n--@sql s\nselect '${D}';\n--}\n"
    )
    job = compile_text(text, "t.vsql")
    assert job.nodes[0].is_block is True
    assert job.nodes[1].parallel_work_id == ""
    assert job.nodes[1].end_line == 10
    plan = job_to_plan(job)
    assert plan["loops"][0]["end_line"] == 10
    restored = plan_to_job(plan)
    assert restored.nodes[1].parallel_work_id == ""


# ---------------------------------------------------------------- 模板夹具

def test_month_fixture_expansion_dynamic_partition_and_insert_order():
    job = compile_file(MONTH_FIXTURE)
    assert [n.name for n in job.nodes] == [
        "probe", "load", "explicit_cols", "implicit_cols", "export_seg"]
    assert job.nodes[0].check_mode == "meta"
    assert job.nodes[0].check_opts["result"] is False
    assert job.nodes[-1].transforms == [
        "py:demo_mod.normalize", "col=amount type=decimal(18,2)"]
    assert job.nodes[-1].sinks == [
        "parquet:/tmp/demo_out.parquet mode=overwrite algo=gzip",
        "mail:demo_out name=demo.csv task=demo_task",
    ]

    out = run_vsql(
        MONTH_FIXTURE, run_date="20261130", dry_run=True, strict=True,
        check=False, out_dss=["20260131", "20260228"],
        scan_dss="20251231,20260131,20260228", DSS="20260228")
    assert "'20251231','20260131','20260228'" in out
    assert "'20260131','20260228'" in out
    assert "'20260228' as batch_tag" in out
    assert "insert overwrite table demo_share.cust_month_profit_wide" in out
    assert "partition (ob_date)" in out
    assert ("insert overwrite table demo_share.out_explicit\n"
            "partition (ds='20261130') (cust_id, amount)\n"
            "select cust_id, amount") in out
    assert ("insert into demo_share.out_implicit\n"
            "select cust_id, amount, '20261130'") in out
    assert "--@" not in out and "-- =====" not in out
    # 夹具脱敏边界：不得出现 Clip 生产路径/表名
    assert "nabops" not in out and "ccpd_" not in out


def test_loan_fixture_variables_depgate_ddl_and_with_insert():
    job = compile_file(LOAN_FIXTURE)
    assert [n.name for n in job.nodes] == ["ddl", "probe", "insert_loan"]
    assert job.nodes[1].check_mode == "meta"
    out = run_vsql(LOAN_FIXTURE, run_date="20261130", dim_ds="20261130",
                   dry_run=True, strict=True, check=False)
    assert "create table if not exists demo_work.fact_account_loan_ds" in out
    assert "PARTITION (ds='20261130')" in out
    assert "WITH src AS" in out and "INSERT OVERWRITE TABLE" in out
