# -*- coding: utf-8 -*-
"""vsql 代码审查修复回归测试（2026-11-30）。

固化本轮审查修复的 12 项 bug：
  1  formatter 丢 run_date / 2 plan 丢 VarDef.mapping / 3 序数展开吞行注释
  4  table= 死参数 / 5 deps_of 把 create 输出表当依赖 / 6 IR insert 不展开序数
  7  外部 ctx 时 _lazy 为空 / 8 vic_ 裸表不自动切 vPg / 9 静态分区 insert 被误拒
  10 failed 计数被 limit=10 截断 / 11 reclaim_stale 绕过 max_retries
  12 emit_statement 方言大小写敏感

py3.6 兼容：禁 f-string / walrus / dataclasses。
"""
import json

import pytest

from vools.sql import vsql
from vools.sql.vsql import ordinals as O
from vools.sql.vsql import parallel as par
from vools.sql.vsql import plan as vplan
from vools.sql.core.emitter import UnknownEmitterError
from vools.sql.vsql.errors import VsqlError
from vools.sql.vsql.parser import compile_text
from vools.sql.vsql.runtime import (
    CTX, Runtime, default_runtime, deps_of,
)


class TestReviewFixes(object):

    def test_formatter_injects_run_date(self):
        """修复 1：{run_date+1} 必须基于运行日而非进程今天。"""
        tpl = ("--@var { DSS <- '20260101' ; }\n"
               "select * from db.t where dt='{run_date+1}' ;\n")
        job = compile_text(tpl)
        rt = Runtime(run_date="20260101")
        ctx = job.eval_vars(rt)
        seg = [n for n in job.nodes if getattr(n, "text", None)][0]
        out = str(rt.render(seg.text, ctx))
        assert "20260102" in out
        assert "20261130" not in out

    def test_plan_roundtrip_preserves_var_mapping(self, tmp_path):
        """修复 2：plan round-trip 保留 <~ 占位符映射，emit 不抛 MissingVar。"""
        frag = tmp_path / "frag.sql"
        frag.write_text("select * from s where tag=${DAY};", encoding="utf-8")
        tpl = ("--@var {\nfrag <~ 'frag.sql' DAY=\"'sfx'\";\n}\n"
               "--@sql s\n${frag}\n")
        j0 = vsql.compile_text(tpl, path=str(tmp_path / "t.vsql"))
        p = vplan.job_to_plan(j0)
        assert p["vars"][0]["mapping"] == {"DAY": "'sfx'"}
        j1 = vplan.plan_to_job(json.loads(json.dumps(p)))
        assert j1.var_defs[0].mapping == {"DAY": "'sfx'"}
        assert "'sfx'" in j1.emit_sql(default_runtime())

    def test_plan_roundtrip_old_plan_without_mapping(self, tmp_path):
        """修复 2 兼容：缺 mapping 字段的旧 plan 仍可装载。"""
        p = {"version": 1, "src": "t.vsql", "base_dir": "", "source": "",
             "vars": [{"name": "x", "kind": "str", "value": "1",
                       "line": 1, "pg": False, "expr": False}],
             "nodes": []}
        job = vplan.plan_to_job(json.loads(json.dumps(p)))
        assert job.var_defs[0].mapping == {}

    def test_ordinal_line_comment_not_alias(self):
        """修复 3：SELECT 列内 `-- as y` 不得被当别名吞掉 ORDER BY。"""
        sql = "select a -- as y\n, b from t group by 1 order by 2 desc"
        out = O.expand_ordinals(sql)
        assert out.endswith("order by b desc")
        assert "group by a -- as y" in out

    def test_ordinal_quoted_alias_stripped(self):
        """修复 3b：带引号别名不进 GROUP BY 表达式本体。"""
        out = O.expand_ordinals('select a as "my col", b from t group by 1')
        assert "group by a" in out
        assert out.rstrip().endswith("group by a")
        assert 'group by a as "my col"' not in out

    def test_check_table_kw_normalized_to_tb(self):
        """修复 4：table= 与 tb= 同义，归一到 tb。"""
        job = compile_text("--@check table=db.t col=cnt op=> thr=0\n"
                           "select 1 from db.t ;\n")
        opts = job.nodes[0].check_opts
        assert opts.get("tb") == "db.t"
        assert "table" not in opts
        assert opts.get("mode") == "tb"

    def test_deps_of_create_target_excluded(self):
        """修复 5：create table 输出表不算依赖。"""
        sql = "create table db.out partition(ds) as select * from db.src"
        assert deps_of(sql) == ["db.src"]
        sql2 = "create table if not exists db.out partition(ds) as select * from db.src"
        assert deps_of(sql2) == ["db.src"]

    def test_ir_insert_expands_ordinals_idempotent(self):
        """修复 6：IR 节点 insert 也展开序数，且二次 emit 幂等。"""
        sql = ("insert into db.t select a, count(*) as cnt "
               "from db.src group by 1 order by 2 desc")
        node = vsql.statement_to_ir(sql)
        o1 = vsql.emit_statement(node, "oracle")
        o2 = vsql.emit_statement(o1, "oracle")
        assert "group by a" in o1
        assert o1 == o2

    def test_external_ctx_lazy_file_var(self, tmp_path):
        """修复 7：外部传 ctx 时文件变量的循环占位符仍渲染。"""
        fp = tmp_path / "frag.sql"
        fp.write_text("select ds='${D}'", encoding="utf-8")
        tpl = ("--@var {\n MD <~ '%s' ;\n}\n"
               "--@loop L(D) {\nselect ${MD} ;\n}\n") % str(fp).replace("\\", "/")
        job = vsql.compile_text(tpl)
        ctx = CTX()
        ctx.put("MD", "select ds='${D}'")
        ctx.put("D", "x,y")
        out = job.emit_sql(default_runtime(), ctx=ctx, header=False)
        assert "${D}" not in out
        assert "'x'" in out and "'y'" in out

    def test_vic_prefix_auto_pg(self):
        """修复 8：裸 vic_ 表名自动切 vPg。"""
        calls = []

        def vdf(_sql):
            calls.append("vdf")
            return ("x",), [(1,)]

        def vpg(_sql):
            calls.append("vpg")
            return ("x",), [(2,)]

        rt = Runtime(vdf=vdf, vpg=vpg, log=lambda m: None)
        rt.query_values("select x from vic_stat2027_runner_tasks")
        assert calls == ["vpg"]

    def test_static_partition_insert_allowed(self):
        """修复 9：静态分区 insert 交给 Spark 原生，不被误拒。"""
        calls = []
        rt = Runtime(vdf=lambda s: None, log=lambda m: None)
        rt.run_sql = lambda s: calls.append(s)
        rt.run_statement(
            "insert overwrite table db.t partition(ds='20261128') "
            "select a from db.src")
        assert len(calls) == 1
        assert "partition(ds='20261128')" in calls[0]

    def test_run_parallel_failed_count_not_truncated(self, monkeypatch):
        """修复 10：failed 计数取 summary 全量，不受 failures(limit=10) 截断。"""
        class FakeQ(object):
            def __init__(self, *a, **k):
                self.items = [(i, i, "i%d" % i, json.dumps({"d": "d"}), 0, 1)
                              for i in range(1, 16)]
                self.c = 0

            def ensure_table(self): pass

            def insert_items(self, *a, **k): return 15

            def reclaim_stale(self, *a): return 0

            def claim(self, *a):
                if self.c >= 15:
                    return None
                row = self.items[self.c]
                self.c += 1
                return row

            def start_heartbeat(self, t): pass

            def stop_heartbeat(self): pass

            def pending_count(self, *a): return 15 - self.c

            def summary(self, *a): return {"FAILED": 15}

            def failures(self, *a, **k): return [("x", "e")] * 10

            def done(self, *a, **k): pass

            def close(self): pass

        monkeypatch.setattr(par, "TaskQueue", FakeQ)
        old = Runtime.run_statement

        def boom(self, sql, row_expect=None):
            raise VsqlError("boom")

        monkeypatch.setattr(Runtime, "run_statement", boom)
        rt = default_runtime()
        job = compile_text("--@var {\nd <- 'x';\n}\n"
                           "--@loop L(d) parallel_work_id=\"\" {\nselect 1;\n}\n")
        ctx = job.eval_vars(rt)
        ctx.put("d", ",".join("d%d" % i for i in range(15)))
        r = par.run_parallel(job, rt, "k" * 24, "e", ctx=ctx, poll=0,
                             log=lambda m: None)
        assert r["failed"] == 15

    def test_reclaim_stale_counts_retry(self, monkeypatch):
        """修复 11：回收计入重试，耗尽重试的置 FAILED 使批次收敛。"""
        sqls = []

        class Cur(object):
            rowcount = 1

            def execute(self, sql, params=None):
                sqls.append(" ".join(sql.split()))

            def close(self): pass

        class Conn(object):
            def cursor(self): return Cur()

            def commit(self): pass

        class FakePG(object):
            @staticmethod
            def connect(dsn): return Conn()

        monkeypatch.setattr(par, "_psycopg2", FakePG)
        q = par.TaskQueue(dsn="virtual")
        q.reclaim_stale("k", 30)
        assert any("retry_count" in s for s in sqls)
        assert any("state='FAILED'" in s for s in sqls)

    def test_emit_statement_dialect_case_insensitive(self):
        """修复 12：方言大小写不敏感；未知方言仍 fail-fast。"""
        out = vsql.emit_statement("select a from t group by 1", "SPARK")
        assert "group by a" in out
        with pytest.raises(UnknownEmitterError):
            vsql.emit_statement("select 1", "mysql")
