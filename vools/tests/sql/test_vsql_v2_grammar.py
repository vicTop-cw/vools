# -*- coding: utf-8 -*-
"""v2 语法对齐（vsql-mbt）：S5 统一终结符 ``--}`` / S6 ``@block``。

真源：../vsql-mbt/PLAN_DAG_MODES_20261201.md + docs/GRAMMAR_NOTES.md。
本仓范围：docs/PLAN_vsql_align_mbt_v2_20261202.md P1（S5/S6）。

Python 3.6 兼容：不用 f-string / 海象 / dataclasses。
"""
import json

import pytest

from vools.sql.vsql import plan as vplan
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


# ------------------------------------------------------------ S7 --@after

class TestS7After(object):

    def test_four_forms(self):
        job = _job(
            "--@after a.vsql\n"
            "--@after b.vsql#2\n"
            "--@after c.vsql#[1,3,5]\n"
            "--@after d.vsql#agg_month\n"
            "select 1;\n")
        seg = job.nodes[0]
        assert len(seg.afters) == 4
        assert seg.afters[0] == {"file": "a.vsql", "segs": []}
        assert seg.afters[1] == {"file": "b.vsql", "segs": ["2"]}
        assert seg.afters[2] == {"file": "c.vsql", "segs": ["1", "3", "5"]}
        assert seg.afters[3] == {"file": "d.vsql", "segs": ["agg_month"]}

    def test_multi_target_on_one_line_and_dedup(self):
        job = _job("--@after a.vsql, b.vsql#2\n--@after a.vsql\nselect 1;\n")
        seg = job.nodes[0]
        assert len(seg.afters) == 2          # 堆叠去重
        assert [d["file"] for d in seg.afters] == ["a.vsql", "b.vsql"]

    def test_afters_attach_to_next_segment_only(self):
        # 注：连续 SQL 行按 v2 属**同一段**（段 = 连续 SQL 区域），故用注解切出两段
        job = _job("--@after a.vsql\nselect 1;\n--@check need=1\nselect 2;\n")
        assert len(job.nodes) == 2
        assert len(job.nodes[0].afters) == 1
        assert job.nodes[1].afters == []

    def test_malformed_are_rejected(self):
        for bad in ("--@after\n", "--@after a.vsql#\n", "--@after #2\n",
                    "--@after a.vsql#[1,]\n", "--@after a.vsql#a b\n",
                    "--@after a.vsql#[1,3\n"):
            with pytest.raises(ParseError):
                _job(bad + "select 1;\n")

    def test_segment_number_constraints(self):
        for bad in ("--@after a.vsql#0\n", "--@after a.vsql#01\n",
                    "--@after a.vsql#[-1]\n"):
            with pytest.raises(ParseError):
                _job(bad + "select 1;\n")

    def test_outside_project_is_rejected(self):
        for bad in ("--@after /abs/x.vsql\n", "--@after C:\\\\abs\\\\x.vsql\n"):
            with pytest.raises(ParseError):
                _job(bad + "select 1;\n")


# ------------------------------------------- S8 transform / sink / dialect

class TestS8Transform(object):

    def test_py_form(self):
        job = _job("--@transform py:my.mod.func\nselect 1;\n")
        assert job.nodes[0].transforms == ["py:my.mod.func"]

    def test_col_type_and_col_as_forms(self):
        job = _job("--@transform col=amt type=decimal(18,2)\n"
                   "--@transform col=amt as=amount\n"
                   "select 1;\n")
        assert job.nodes[0].transforms == ["col=amt type=decimal(18,2)",
                                          "col=amt as=amount"]

    def test_invalid_forms(self):
        for bad in ("--@transform\n", "--@transform py:bad\n",
                    "--@transform col=amt type=x as=y\n",
                    "--@transform foo=1\n", "--@transform type=x\n"):
            with pytest.raises(ParseError):
                _job(bad + "select 1;\n")


class TestS8Sink(object):

    def test_four_endpoints(self):
        job = _job("--@sink hive:dwh.t1\n"
                   "--@sink pg:t1 mode=overwrite\n"
                   "--@sink mail:t1 algo=gzip name=f.csv\n"
                   "--@sink parquet:/tmp/x\n"
                   "select 1;\n")
        assert len(job.nodes[0].sinks) == 4
        assert job.nodes[0].sinks[1] == "pg:t1 mode=overwrite"

    def test_extended_sink_forms_passthrough(self):
        job = _job("--@sink xlsx:t batch=1 sheet=Sheet0\n"
                   "--@sink pg:t note=hello\n"
                   "select 1;\n")
        assert job.nodes[0].sinks == [
            "xlsx:t batch=1 sheet=Sheet0", "pg:t note=hello"]

    def test_invalid_sinks(self):
        for bad in ("--@sink\n", "--@sink nope\n", "--@sink pg:t mode=upsert\n",
                    "--@sink pg:t mode=\n"):
            with pytest.raises(ParseError):
                _job(bad + "select 1;\n")


class TestS8Dialect(object):

    def test_alias_normalisation(self):
        job = _job("--@dialect sparksql\nselect 1;\n--@dialect postgres\nselect 2;\n")
        assert job.nodes[0].dialect == "spark"
        assert job.nodes[1].dialect == "pg"

    def test_unknown_and_duplicate(self):
        with pytest.raises(ParseError):
            _job("--@dialect sqlserver\nselect 1;\n")
        with pytest.raises(ParseError):
            _job("--@dialect spark\n--@dialect pg\nselect 1;\n")


class TestS8EtlPassthrough(object):

    def test_etl_is_passed_through_not_structured(self):
        job = _job("--@etl something\nselect 1;\n")
        assert len(job.nodes) == 1
        assert "--@etl something" in job.nodes[0].text

    def test_other_unknown_annotations_passthrough(self):
        # D3 对齐 vsql-mbt（scan.mbt 兜底 Raw）：未知注解**原样透传**（不再报错）；
        # 笔误防呆交给 lint 的 W_UNKNOWN_ANNOTATION。
        job = _job("--@nope x\nselect 1;\n")
        assert len(job.nodes) == 1
        assert "--@nope x" in job.nodes[0].text


# ---------------------------------------------------- S9 @run 家族方言化

class TestS9RunFamily(object):

    def test_five_dialects_and_bare_run(self):
        job = _job("--@var {\n"
                   "A <- 'x'\n"
                   "--@run R0 <- 'select 1'\n"
                   "--@run_sqlite R1 <- 'select 1'\n"
                   "--@run_pg R2 <- 'select 1'\n"
                   "--@run_mysql R3 <~ 'f.sql'\n"
                   "--@run_oracle R4 <- 'select 1'\n"
                   "--@run_spark R5 <- 'select 1'\n"
                   "--}\nselect 1;\n")
        by = dict((v.name, v) for v in job.var_defs)
        assert by["R0"].dialect == "" and by["R0"].run_form == "sql"
        assert by["R1"].dialect == "sqlite"
        assert by["R2"].dialect == "pg" and by["R2"].pg is True
        assert by["R3"].dialect == "mysql" and by["R3"].run_form == "file"
        assert by["R4"].dialect == "oracle"
        assert by["R5"].dialect == "spark"
        assert by["A"].dialect == "" and by["A"].run_form == ""

    def test_unknown_suffix_is_rejected(self):
        with pytest.raises(ParseError):
            _job("--@var {\n--@run_sqlserver X <- 'q'\n--}\nselect 1;\n")

    def test_backward_compatible_fields(self):
        """旧字段（kind=run_file / pg）保持不变，供既有消费者读取。"""
        job = _job("--@var {\n--@run_pg A <~ 'f.sql'\n--}\nselect 1;\n")
        v = job.var_defs[0]
        assert v.kind == "run_file"
        assert v.pg is True


# ------------------------------------------------------ P2 plan IR 追加键

_P2_TEXT = (
    "--@var {\n"
    "DSS <- '202601,202602'\n"
    "F <~ 'f.txt'\n"
    "--@run_pg R <~ 'f.sql'\n"
    "--}\n"
    "--@after a.vsql#2\n"
    "--@transform py:m.f\n"
    "--@sink pg:t mode=append\n"
    "--@dialect postgres\n"
    "--@block prep { set a=1; set b=2; --}\n"
    "--@loop mon_loop(DSS) {\n"
    "select 1;\n"
    "--}\n"
    "--@loop file_loop(F) {\n"
    "select 2;\n"
    "--}\n")


class TestP2PlanIR(object):

    def test_plan_carries_v2_keys(self):
        plan = vplan.job_to_plan(_job(_P2_TEXT))
        assert plan["version"] == 1                      # 仍为 v1（只追加）
        by = dict((v["name"], v) for v in plan["vars"])
        assert by["R"]["dialect"] == "pg"
        assert by["R"]["run_form"] == "file"
        assert by["R"]["pg"] is True                     # 旧键保留
        assert by["DSS"]["dialect"] == "" and by["DSS"]["run_form"] == ""

        blk = [n for n in plan["segments"] if n["kind"] == "block"][0]
        assert blk["dialect"] == "pg"                    # postgres → pg 归一
        assert blk["transforms"] == ["py:m.f"]
        assert blk["sinks"] == ["pg:t mode=append"]
        assert blk["after"] == [{"file": "a.vsql", "segs": ["2"]}]

        loops = dict((n["name"], n) for n in plan["loops"])
        assert loops["mon_loop"]["mode"] == "static"     # 字面量 2 项 ≤100
        assert loops["file_loop"]["mode"] == "dynamic"   # file 变量不可编译期解
        assert "nodes" not in plan and "src" not in plan

    def test_roundtrip_preserves_v2_keys(self):
        job = _job(_P2_TEXT)
        plan = vplan.job_to_plan(job)
        job2 = vplan.plan_to_job(json.loads(json.dumps(plan)))
        plan2 = vplan.job_to_plan(job2)
        assert plan2 == plan                             # 追加键回读保真

    def test_old_plan_without_new_keys_still_loads(self):
        old = {"version": 1, "src": "x.vsql", "vars": [
            {"name": "A", "kind": "str", "value": "v", "line": 1,
             "pg": False, "expr": False}],
            "nodes": [{"kind": "segment", "name": None, "text": "select 1;",
                       "line": 2, "check": False, "check_mode": None,
                       "check_opts": {}, "save": None, "loops": []}]}
        job = vplan.plan_to_job(old)                     # 不得因缺新键而炸
        assert job.var_defs[0].dialect == ""
        assert job.nodes[0].transforms == []
        assert job.nodes[0].is_block is False


# ---------------------------------------------------- legacy 行式 @var（对齐 mbt）

class TestLegacyVarLine(object):
    """v2 对齐 vsql-mbt：legacy 行式 `--@var <名> <值>`（deprecated；mbt golden 在用）。"""

    def test_line_form_parses_as_str_var(self):
        job = _job("--@var dt 2026-11-28\nselect '${dt}';\n")
        assert [(v.name, v.kind, v.value) for v in job.var_defs] == [
            ("dt", "str", "2026-11-28")]

    def test_line_form_multiword_value_kept_verbatim(self):
        job = _job("--@var mons 202601,202602\nselect 1;\n")
        assert job.var_defs[0].value == "202601,202602"

    def test_line_form_missing_value_errors(self):
        with pytest.raises(ParseError):
            _job("--@var onlyname\nselect 1;\n")

    def test_line_form_bad_name_errors(self):
        with pytest.raises(ParseError):
            _job("--@var 1bad x\nselect 1;\n")


# ---------------------------------------------------- @loop 行尾参数 fail-closed

class TestLoopParamFailClosed(object):
    """@loop 行尾参数 fail-closed：未知 / 漏引号参数不得被静默丢弃（行尾带 `{` 也一样）。"""

    def test_unknown_kv_with_brace_rejected(self):
        with pytest.raises(ParseError):
            _job("--@var {\nDSS <- 'a,b'\n--}\n"
                 "--@loop l(DSS) foo=1 {\nselect 1;\n--}\n")

    def test_unquoted_pwid_rejected(self):
        # 漏引号的 parallel_work_id 曾因行尾 `{` 被跳过 → 参数被吞，循环意外变并行
        with pytest.raises(ParseError):
            _job("--@var {\nDSS <- 'a,b'\n--}\n"
                 "--@loop l(DSS) parallel_work_id=w1 {\nselect 1;\n--}\n")

    def test_quoted_pwid_ok(self):
        job = _job("--@var {\nDSS <- 'a,b'\n--}\n"
                   "--@loop l(DSS) parallel_work_id=\"w1\" {\nselect 1;\n--}\n")
        assert job.nodes[0].parallel_work_id == "w1"

    def test_bare_brace_loop_ok(self):
        job = _job("--@loop l(X) {\nselect 1;\n--}\n")
        assert job.nodes[0].name == "l"


# ------------------------------------------- P1 --@endloop 兼容收尾（SYNTAX §1）

class TestEndloopCompat(object):

    def test_endloop_closes_loop_equivalently(self):
        canonical = _job("--@loop L(D) {\nselect '${D}';\n--}\n")
        compat = _job("--@loop L(D) {\nselect '${D}';\n--@endloop\n")
        assert len(canonical.nodes) == 1 and len(compat.nodes) == 1
        assert compat.nodes[0].body[0].text == canonical.nodes[0].body[0].text

    def test_dangling_endloop_reports_lint_code(self):
        from vools.sql.vsql.lint import lint
        job = _job("--@endloop\nselect 1;\n")   # 解析仍成功
        assert any(f.code == "E_LOOP_UNCLOSED" for f in lint(job).findings)
