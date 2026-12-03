# -*- coding: utf-8 -*-
"""P3 语义与静态检查（vsql-mbt 对齐）：S13 legacy 检查站 / S14 静态 lint / S15 转义。

真源：../vsql-mbt/PLAN_DAG_MODES_20261201.md（§5 lint 规则、§4 占位符转义）
      + core/check_parse.mbt（legacy 语法）+ analyze/lint.mbt（规则码）
      + core/render.mbt（escape-wins）。
本仓范围：docs/PLAN_vsql_align_mbt_v2_20261202.md P3（S13/S14/S15）。

Python 3.6 兼容：不用 f-string / 海象 / dataclasses。
"""
import pytest

from vools.sql.vsql import (
    Runtime, compile_text, deps_of, lint, lint_with_severity,
    render_lint_text, writes_of,
)
from vools.sql.vsql.errors import ParseError, VsqlError
from vools.sql.vsql.parser import Job, Segment


def _job(text):
    return compile_text(text, path="<text>")


def _codes(text):
    return lint(_job(text)).codes()


def _manual_job(segments):
    return Job("<text>", r"E:\IDEProjects\AI", [], segments)


# ============================================================ S13 legacy 检查站

class TestS13LegacyCheck(object):
    """v0 `@check <target> <op> <expected>`（弃用）解析为 legacy 模式。"""

    def test_triplet_basic(self):
        seg = _job("--@check rows_loaded > 0\nselect 1 from db.a;\n").nodes[0]
        assert seg.check_mode == "legacy"
        assert seg.check_opts["target"] == "rows_loaded"
        assert seg.check_opts["op"] == ">"
        assert seg.check_opts["expected"] == "0"

    def test_triplet_multi_token_expected(self):
        seg = _job("--@check a >= 100 and b\nselect 1 from db.a;\n").nodes[0]
        assert seg.check_mode == "legacy"
        assert (seg.check_opts["target"], seg.check_opts["op"],
                seg.check_opts["expected"]) == ("a", ">=", "100 and b")

    def test_op_in_list(self):
        seg = _job("--@check x in (1,2)\nselect 1 from db.a;\n").nodes[0]
        assert seg.check_mode == "legacy"
        assert seg.check_opts["op"] == "in"
        assert seg.check_opts["expected"] == "(1,2)"

    def test_no_op_triplet_is_empty(self):
        seg = _job("--@check onlytoken\nselect 1 from db.a;\n").nodes[0]
        assert seg.check_mode == "legacy"
        assert (seg.check_opts["target"], seg.check_opts["op"],
                seg.check_opts["expected"]) == ("", "", "")

    def test_structured_forms_are_not_legacy(self):
        # k=v / skip / wait(...) / 已知模式头 一律按结构化解析（不误判 legacy）。
        cases = {
            "need=1": "meta",
            "skip": "meta",
            "wait(interval=1)": "meta",
            "": "meta",
            "result": "result",
            "assert expect=>0": "assert",
            "tb=db.t": "tb",
            "rule=k": "tb",
        }
        for spec, mode in cases.items():
            seg = _job("--@check %s\nselect 1 from db.a;\n" % spec).nodes[0]
            assert seg.check_mode == mode, (spec, seg.check_mode)

    def test_legacy_gate_skipped_at_run(self):
        rt = Runtime(run_date="2026-12-03")
        logs = []
        res = _job("--@check rows_loaded > 0\nselect 1 from db.a;\n").run(
            rt, dry_run=True, log=lambda m: logs.append(m))
        assert res["dry_run"] == 1
        assert any("legacy" in m for m in logs)

    def test_lint_warns_legacy(self):
        assert "W_CHECK_LEGACY" in _codes("--@check rows_loaded > 0\nselect 1 from db.a;\n")


# ============================================================ S14 静态 lint 规则

class TestS14Lint(object):

    def test_writes_of_helper(self):
        assert writes_of("insert overwrite table db.t select * from db.s;") == ["db.t"]
        assert writes_of("create table if not exists db.u (a int);") == ["db.u"]
        assert writes_of("select * from db.s;") == []

    def test_backtick_identifiers_stripped(self):
        # 金样 119：反引号标识符须剥壳识别（对齐 mbt deps.mbt::strip_backticks）。
        # 回归锁：曾把 `` `dwh`.`t` `` 里的 insert 目标误判为表名 "table"。
        assert deps_of("SELECT `col1` FROM `dwh`.`qt1` WHERE dt='x';") == ["dwh.qt1"]
        assert writes_of("insert overwrite table `dwh`.`t` select 1;") == ["dwh.t"]

    def test_order_conflict(self):
        text = ("--@sql st1\nselect * from db.t;\n"
                "--@sql st2\ninsert overwrite table db.t select * from db.s;\n")
        assert "E_ORDER_CONFLICT" in _codes(text)

    def test_forward_self_read_is_legal(self):
        # 段 1 写 T、段 2 读 T：正向自读合法，不报 E_ORDER_CONFLICT。
        text = ("--@sql st1\ninsert overwrite table db.t select 1;\n"
                "--@sql st2\nselect * from db.t;\n")
        assert "E_ORDER_CONFLICT" not in _codes(text)

    def test_uncovered_dep(self):
        assert "W_UNCOVERED_DEP" in _codes("select x from dwh.dim;\n")

    def test_uncovered_dep_suppressed_by_after(self):
        codes = _codes("--@after other.vsql\nselect x from dwh.dim;\n")
        assert "W_UNCOVERED_DEP" not in codes

    def test_sql_dup_manual_job(self):
        # compile_text 的 validate() 已先拒 @sql 重名；lint 侧同样能判（纵深防御）。
        s1 = Segment("select 1 from db.s;", 1)
        s1.name = "a"
        s2 = Segment("select 2 from db.s;", 3)
        s2.name = "a"
        assert "E_SQL_DUP" in lint(_manual_job([s1, s2])).codes()

    def test_loop_limit_over_cap(self):
        big = ",".join(str(i) for i in range(5001))
        text = ("--@var {\nDSS <- '%s'\n--}\n--@loop l(DSS) {\nselect 1;\n--}\n" % big)
        assert "E_LOOP_LIMIT" in _codes(text)

    def test_loop_limit_under_cap_silent(self):
        small = ",".join(str(i) for i in range(300))
        text = ("--@var {\nDSS <- '%s'\n--}\n--@loop l(DSS) {\nselect 1;\n--}\n" % small)
        assert "E_LOOP_LIMIT" not in _codes(text)

    def test_parallel_var_undefined(self):
        text = ('--@var {\nDSS <- \'a,b\'\n--}\n'
                '--@loop l(DSS) parallel_work_id="${NOPE}" {\nselect 1;\n--}\n')
        assert "E_PARALLEL_VAR" in _codes(text)

    def test_parallel_var_defined_ok(self):
        text = ('--@var {\nDSS <- \'a,b\'\nENG <- \'e1\'\n--}\n'
                '--@loop l(DSS) parallel_work_id="${ENG}" {\nselect 1;\n--}\n')
        assert "E_PARALLEL_VAR" not in _codes(text)

    def test_save_no_write(self):
        text = "--@save dir:'/tmp/x'\n--@block b {\nselect 1;\n--}\n"
        assert "E_SAVE_NO_WRITE" in _codes(text)

    def test_save_with_write_ok(self):
        text = ("--@save dir:'/tmp/x'\n"
                "--@block b {\ninsert overwrite table db.t select 1;\n--}\n")
        assert "E_SAVE_NO_WRITE" not in _codes(text)

    def test_clean_document_is_ok(self):
        r = lint(_job("insert overwrite table db.t select 1;\n"))
        assert r.ok
        assert r.codes() == []
        assert render_lint_text(r) == "ok"

    def test_severity_upgrade_warning_to_error(self):
        r = lint_with_severity(_job("select x from dwh.dim;\n"),
                               {"W_UNCOVERED_DEP": "error"})
        assert r.errors == 1 and r.warnings == 0
        assert render_lint_text(r).startswith("E:1 W_UNCOVERED_DEP")

    def test_severity_accepts_pairs_and_ignores_unknown(self):
        job = _job("select x from dwh.dim;\n")
        r = lint_with_severity(job, [("W_UNCOVERED_DEP", "error")])
        assert r.errors == 1
        # 不存在的 code 不影响计数
        r2 = lint_with_severity(job, {"E_NO_SUCH": "error"})
        assert r2.errors == 0 and r2.warnings == 1

    def test_unknown_annotation_warns_after_passthrough(self):
        # D3：未知注解解析层透传（不报错），lint 点名（防 --@chekc 类笔误）。
        job = _job("--@chekc x\nselect 1 from db.s;\n")
        assert len(job.nodes) == 1
        assert "--@chekc x" in job.nodes[0].text
        assert "W_UNKNOWN_ANNOTATION" in lint(job).codes()

    def test_known_annotation_not_flagged(self):
        codes = _codes("--@depgate need=1\nselect 1 from db.s;\n")
        assert "W_UNKNOWN_ANNOTATION" not in codes
        # `--@etl` 历史透传形态按未知注解点名（v2 已不实现）。
        assert "W_UNKNOWN_ANNOTATION" in _codes("--@etl x\nselect 1 from db.s;\n")

    def test_report_helpers(self):
        r = lint(_job("select x from dwh.dim;\n"))
        assert r.codes() == ["W_UNCOVERED_DEP"]
        assert r.error_codes() == []
        assert r.ok is True

    def test_severity_invalid_level_keeps_original(self):
        r = lint_with_severity(_job("select x from dwh.dim;\n"),
                               {"W_UNCOVERED_DEP": "bogus"})
        assert r.warnings == 1 and r.errors == 0

    def test_render_lint_text_lists_all_findings(self):
        r = lint(_job("--@nope y\nselect 1 from dwh.dim;\n"))
        assert len(r.findings) == 2
        out = render_lint_text(r)
        assert out.count("W_UNKNOWN_ANNOTATION") == 1
        assert out.count("W_UNCOVERED_DEP") == 1

    def test_block_name_not_flagged_as_sql_dup(self):
        # 同名 block 在 validate() 已先拒（与 @sql 重名同层）；lint 规则只查 @sql，
        # 手工构造同名 block 的 Job 不应报 E_SQL_DUP。
        with pytest.raises(ParseError):
            _job("--@block b {\nselect 1;\n--}\n--@block b {\nselect 2;\n--}\n")
        b1 = Segment("select 1;", 1)
        b1.name = "b"
        b1.is_block = True
        b2 = Segment("select 2;", 3)
        b2.name = "b"
        b2.is_block = True
        assert "E_SQL_DUP" not in lint(_manual_job([b1, b2])).codes()

    def test_loop_limit_non_literal_var_skipped(self):
        # 非 str 字面量（表达式变量）→ 不做静态循环上限判定
        text = ("--@var {\nN <- 7 * 1000\n--}\n"
                "--@loop l(N) {\nselect 1;\n--}\n")
        assert "E_LOOP_LIMIT" not in _codes(text)


# ============================================================ S15 占位符转义

class TestS15Escape(object):
    """escape-wins：`$$`/`$${X}`/`{{X}}`，仅成对才转义，未配对保持字面量。"""

    def _rt(self):
        return Runtime()

    def test_dollar_literal(self):
        rt = self._rt()
        assert rt.render("$$", {}) == "$"
        assert rt.render("a$$b", {}) == "a$b"

    def test_escape_wins_over_substitution(self):
        rt = self._rt()
        assert rt.render("'$${dt}'", {"dt": "2026-11-28"}) == "'${dt}'"

    def test_brace_pair_unescaped(self):
        rt = self._rt()
        assert rt.render("{{dt}}", {"dt": "x"}) == "{dt}"
        assert rt.render("{{}}", {}) == "{}"
        assert rt.render("{{{dt}}}", {"dt": "x"}) == "{{dt}}"

    def test_unpaired_brace_stays_literal(self):
        rt = self._rt()
        assert rt.render("{{dt", {}) == "{{dt"
        assert rt.render("}}", {}) == "}}"

    def test_dollar_brace_combo(self):
        rt = self._rt()
        # $${{dt}} -> 字面 $ + 字面 {dt}
        assert rt.render("$${{dt}}", {"dt": "x"}) == "${dt}"

    def test_placeholder_forms_still_substitute(self):
        rt = self._rt()
        assert rt.render("${dt}", {"dt": "D"}) == "D"
        assert rt.render("$dt", {"dt": "D"}) == "D"
        assert rt.render("{dt}", {"dt": "D"}) == "D"
        assert rt.render("$5 ${dt}", {"dt": "D"}) == "$5 D"

    def test_brace_with_dollar_keeps_braces_and_substitutes(self):
        # D4（vools 侧已修）：对齐 mbt 按 `$` 切块——`{{…$…}}` 花括号保字面、
        # 内部 ${X} 照常替换。
        rt = self._rt()
        assert rt.render("{{a${dt}}}", {"dt": "2026-11-28"}) == "{{a2026-11-28}}"

    def test_brace_with_unbraced_dollar_stays_literal(self):
        # mbt 不替换不带花括号的 `$X` → 花括号内的 `$X` 保字面
        rt = self._rt()
        assert rt.render("{{$X}}", {"X": "1"}) == "{{$X}}"

    def test_brace_inner_missing_var_passes_through(self):
        # 裁决 A / SYNTAX §3：花括号内未绑定的 ${X} 原样透传，不报错也不吞成空串
        rt = self._rt()
        assert rt.render("{{a${nope}}}", {}) == "{{a${nope}}}"

    def test_no_internal_placeholder_leak(self):
        # `{{$$X}}`：$$ 转义 + 花括号共存时不得残留内部占位符（\x00…\x00）
        rt = self._rt()
        assert "\x00" not in rt.render("{{$$X}}", {})


# ------------------------------- P1 @dialect 错误码/警告对齐（SYNTAX §4.12/§6）

class TestDialectCodes(object):

    def test_w_dialect_unknown_is_non_blocking(self):
        job = _job("--@dialect pg\nselect 1;\n")
        report = lint(job, available_dialects=["sqlite"])
        assert "W_DIALECT_UNKNOWN" in [f.code for f in report.findings]
        assert report.ok is True                      # warning 不阻断

    def test_static_syntax_code_preserved(self):
        with pytest.raises(ParseError) as ei:
            _job("--@dialect ???\nselect 1;\n")
        assert "E_DIALECT_SYNTAX" in str(ei.value)
        with pytest.raises(ParseError) as ei:
            _job("--@dialect spark\n--@dialect pg\nselect 1;\n")
        assert "E_DIALECT_SYNTAX" in str(ei.value)

    def test_runtime_unconfigured_is_fail_closed(self):
        rt = Runtime(run_date="20261113", log=lambda m: None)  # 无 pg runtime
        job = _job("--@dialect pg\nselect 1;\n")
        with pytest.raises(VsqlError) as ei:
            job.run(rt, dry_run=True)
        msg = str(ei.value)
        assert "E_DIALECT_RUNTIME" in msg
        assert "sqlite" in msg                        # 列出可用方言

    def test_configured_dialect_runs(self):
        rt = Runtime(run_date="20261113", log=lambda m: None,
                     extra_ns={"dialects": ["pg"]})
        job = _job("--@dialect pg\nselect 1;\n")
        assert job.run(rt, dry_run=True)["dry_run"] == 1


# ------------------------- P2 引用绑定与六占位符逐格对拍（SYNTAX §2/§3.2）

class TestReferenceBindingAndGrid(object):

    def _rt(self):
        return Runtime(run_date="20261113", log=lambda m: None)

    def test_reference_binding_from_base_ctx(self):
        job = _job("--@var { run_date <- run_date ; }\nselect '${run_date}' ;\n")
        out = job.emit_sql(self._rt())
        assert "20261113" in out
        assert "${run_date}" not in out

    def test_reference_binding_prefers_flow_ctx(self):
        job = _job("--@var { A <- 'flow' ; B <- A ; }\nselect '${B}' ;\n")
        assert "'flow'" in job.emit_sql(self._rt())

    def test_file_var_delayed_to_segment_render(self):
        import os
        import tempfile
        d = tempfile.mkdtemp(prefix="vsql_delay_")
        with open(os.path.join(d, "f.sql"), "w", encoding="utf-8") as f:
            f.write("select '${D}' ;\n")
        text = ("--@var { D <- '1,2' ; S <~ 'f.sql' ; }\n"
                "--@loop L(D) {\n--@sql s\n${S}\n--}\n")
        out = compile_text(text, os.path.join(d, "a.vsql")).emit_sql(self._rt())
        assert "select '1'" in out and "select '2'" in out

    @pytest.mark.parametrize("src,expected", [
        ("${X}", "V"),
        ("$${X}", "${X}"),
        ("$$", "$"),
        ("{{X}}", "{X}"),
        ("{{a${X}}}", "{{aV}}"),
        ("{{$X}}", "{{$X}}"),
    ])
    def test_six_placeholder_grid(self, src, expected):
        job = _job("--@var { X <- 'V' ; }\nselect '%s' ;\n" % src)
        assert expected in job.emit_sql(self._rt())
