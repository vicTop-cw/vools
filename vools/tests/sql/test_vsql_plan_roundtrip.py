# -*- coding: utf-8 -*-
"""P4 补强：plan 往返稳定 + emitter 方言契约（字符串逐字 / IR 结构化）回归锁。

来源：FIST 第四轮（plan 往返 + runtime 检查站）审计——本轮**未获产品缺陷**，
补锁防未来漂移。py3.6 兼容：不用 f-string / 海象 / dataclasses。
"""
import json

import pytest

from vools.sql.core.emitter import UnknownEmitterError
from vools.sql.vsql import (
    compile_text, emit_statement, job_to_plan, plan_to_job, statement_to_ir,
    supports_table_show,
)


def _canon(o):
    return json.dumps(o, sort_keys=True, ensure_ascii=False, default=str)


_COMPLEX = (
    "--@var {\nA <- 'x'\n--}\n"
    "--@sql s1\n"
    "--@after o.vsql#1\n"
    "--@transform py:mod.fn\n"
    "--@sink hive:db.t2 mode=append\n"
    "--@dialect sparksql\n"
    "--@save dir:'/out'\n"
    "--@check assert expect=>0\n"
    "select 1 from db.t where d='${A}';\n"
    "--@block b1 {\nSET x=1;\n--}\n"
    "--@loop l(A) {\nselect 2;\n--}\n"
    "select 3;\n"
)


class TestPlanRoundTrip(object):

    def test_roundtrip_stable(self):
        p1 = job_to_plan(compile_text(_COMPLEX, path="<t>"))
        p2 = job_to_plan(plan_to_job(p1))
        assert _canon(p1) == _canon(p2)

    def test_seg_and_var_fields_preserved(self):
        j1 = compile_text(_COMPLEX, path="<t>")
        j2 = plan_to_job(job_to_plan(j1))

        def sig(j):
            # j.nodes 混有 Segment 与 LoopNode，用 getattr 兼容两种
            return [(getattr(n, "name", None), getattr(n, "is_block", None),
                     getattr(n, "dialect", None),
                     list(getattr(n, "transforms", None) or []),
                     list(getattr(n, "sinks", None) or []),
                     [a["file"] for a in (getattr(n, "afters", None) or [])])
                    for n in j.nodes]

        assert sig(j1) == sig(j2)
        assert [(v.name, v.kind, v.dialect) for v in j1.var_defs] == \
               [(v.name, v.kind, v.dialect) for v in j2.var_defs]

    def test_old_plan_without_new_keys_loads(self):
        job = plan_to_job({"version": 1, "src": "x.vsql", "vars": [], "nodes": []})
        assert job.nodes == []

    def test_unicode_sql_stable(self):
        t = "select '中文' as c from db.t;\n"
        once = job_to_plan(compile_text(t, path="<t>"))
        twice = job_to_plan(plan_to_job(once))
        assert _canon(once) == _canon(twice)


class TestEmitterDialectContract(object):
    """契约：字符串 = 逐字（仅序数展开）；IR = 结构化（含 Spark CTE 提升）。"""

    _INS = "insert into t with x as (select 1) select * from x"

    def test_string_verbatim_oracle(self):
        assert emit_statement(self._INS, "oracle") == self._INS

    def test_string_verbatim_postgres(self):
        assert emit_statement(self._INS, "postgres") == self._INS

    def test_string_spark_no_hoist(self):
        assert emit_statement(self._INS, "spark") == self._INS

    def test_ir_spark_hoists_cte(self):
        out = emit_statement(statement_to_ir(self._INS), "spark")
        assert out == "with x as (select 1) insert into t select * from x"

    def test_ir_postgres_keeps(self):
        assert emit_statement(statement_to_ir(self._INS), "postgres") == self._INS

    def test_unknown_dialect_fails_fast(self):
        with pytest.raises(UnknownEmitterError):
            emit_statement("select 1", "sqlserver")

    def test_supports_table_show(self):
        assert supports_table_show("spark", "show_partitions") is True
        assert supports_table_show("postgres", "show_partitions") is False
