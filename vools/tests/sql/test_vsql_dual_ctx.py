# -*- coding: utf-8 -*-
"""SYNTAX §3 双上下文渲染模型 + §6 W_VAR_UNBOUND（裁决 A）。

判定一律引 SYNTAX 条款号；本文件不复制语法定义。
Python 3.6 兼容：不用 f-string / 海象。
"""
from vools.sql.vsql import Runtime, compile_text, lint


def _rt():
    return Runtime(run_date="20261113", log=lambda m: None)


class TestDualContext(object):

    def test_base_ctx_not_consumed_by_render(self):
        # §3：base_ctx（run_date）不消费不校验，未绑定 ${run_date} 原样透传。
        job = compile_text("select * from db.t where ds='${run_date}' ;", "a.vsql")
        assert "${run_date}" in job.emit_sql(_rt())

    def test_flow_ctx_is_substituted(self):
        job = compile_text("--@var { A <- 'x' ; }\nselect '${A}' ;", "a.vsql")
        assert "'x'" in job.emit_sql(_rt())

    def test_base_ctx_is_explicitly_modeled(self):
        job = compile_text("--@var { A <- 'x' ; }\nselect '${A}' ;", "a.vsql")
        ctx = job.eval_vars(_rt())
        assert ctx.base["run_date"] == "20261113"
        assert ctx["A"] == "x"
        child = ctx.child({"D": "1"})
        assert child.base is ctx.base

    def test_render_never_raises_for_unbound(self):
        rt = _rt()
        assert rt.render("${X}", {}) == "${X}"
        assert rt.render("$X", {}) == "$X"
        assert rt.render("{{a${X}}}", {}) == "{{a${X}}}"


class TestUnboundWarning(object):

    def test_w_var_unbound_excludes_defined_and_loop_vars(self):
        job = compile_text(
            "--@var { D <- '1,2' ; }\n"
            "--@loop L(D) {\nselect '${D}', '${NOPE}' ;\n--}\n", "a.vsql")
        codes = lint(job).codes()
        assert codes.count("W_VAR_UNBOUND") == 1   # 仅 NOPE；D 在 flow_ctx
        assert lint(job).ok is True                # warning 不阻断

    def test_escapes_are_not_warned(self):
        job = compile_text("select '$${X}', '{{X}}' ;", "a.vsql")
        assert "W_VAR_UNBOUND" not in lint(job).codes()

    def test_warning_is_soft_and_severity_tunable(self):
        from vools.sql.vsql import lint_with_severity
        job = compile_text("select '${NOPE}' ;", "a.vsql")
        assert lint(job).ok is True
        report = lint_with_severity(job, {"W_VAR_UNBOUND": "error"})
        assert report.ok is False
