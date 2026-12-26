# -*- coding: utf-8 -*-
"""vsql API 同步 + 通用回溯执行器（G1-G7）测试。

对齐计划 fist-mbt/plan/draft/2026-11-24-vsql-api-sync-backfill.md §三 验收标准：
- G1 mapping 行解析（标识符 KEY 与带引号 token KEY 各 1 例）
- G2 延迟渲染：含 mapping 的 file 变量在 @loop child ctx 内正确渲染
- G3 串行 101 项报错 / parallel_work_id 模式 5001 项才报错
- G4 字面花括号 {{ }} 保留不渲染（与 $$ 系共存）
- G5 无 psycopg2 环境 _run_seq 分片（mock import 失败）
- G6 run_parallel(ctx=) + mapping 模板断言
- G7 TaskQueue.export_csv 导出 summary + failures 明细

Python 3.6 兼容：不用 f-string / 海象 / dataclasses。
"""
import json

import pytest

from vools.sql.vsql.errors import ParseError, VsqlError
from vools.sql.vsql.runtime import Runtime, default_runtime
from vools.sql.vsql import parallel as parallel_mod
from vools.sql.vsql.parallel import TaskQueue, run_parallel
from vools.sql.vsql.parser import compile_text
from vools.sql.backfill import day_list, run_backfill


def _noop(_msg):
    pass


# ---------------------------------------------------------------- G1

class TestG1Mapping(object):

    def test_parse_identifier_key_and_quoted_token_key(self, tmp_path):
        (tmp_path / "frag.sql").write_text(
            "select * from s where ds='{start_ds}' and tag=${DAY};",
            encoding="utf-8")
        tpl = (
            "--@var {\n"
            "frag <~ 'frag.sql' DAY=\"'${d}-sfx'\" "
            "'{start_ds}'=\"date_format(date_sub('${run_date}',1),'yyyyMMdd')\";\n"
            "}\n"
            "select 1;\n"
        )
        job = compile_text(tpl, path=str(tmp_path / "t.vsql"))
        v = job.var_defs[0]
        assert v.kind == "file"
        # 标识符 KEY：render 时替换 {KEY}/${KEY}
        assert v.mapping["DAY"] == "'${d}-sfx'"
        # 带引号 token KEY：整段替换（含引号本身）
        assert v.mapping["'{start_ds}'"] == \
            "date_format(date_sub('${run_date}',1),'yyyyMMdd')"

    def test_parse_bad_mapping_raises(self, tmp_path):
        (tmp_path / "frag.sql").write_text("select 1;", encoding="utf-8")
        tpl = "--@var {\nfrag <~ 'frag.sql' K=v;\n}\nselect 1;\n"
        with pytest.raises(ParseError, match="映射必须是"):
            compile_text(tpl, path=str(tmp_path / "t.vsql"))

    def test_parse_unclosed_path_raises(self, tmp_path):
        tpl = "--@var {\nfrag <~ 'frag.sql\\ oops;\n}\nselect 1;\n"
        with pytest.raises(ParseError):
            compile_text(tpl, path=str(tmp_path / "t.vsql"))


# ---------------------------------------------------------------- G2

class TestG2LazyRender(object):

    def test_file_var_mapping_renders_with_loop_child_ctx(self, tmp_path):
        (tmp_path / "frag.sql").write_text(
            "select * from t where dt='${d}' and tag=${DAY};", encoding="utf-8")
        tpl = (
            "--@var {\n"
            "d <- 'v1,v2';\n"
            "frag <~ 'frag.sql' DAY=\"'sfx'\";\n"
            "}\n"
            "--@loop day_loop(d) {\n"
            "${frag}\n"
            "}\n"
        )
        job = compile_text(tpl, path=str(tmp_path / "t.vsql"))
        rt = default_runtime()
        captured = []
        rt.run_statement = lambda sql, row_expect=None: None
        res = job.run(rt=rt, sink=captured.append)
        assert res["executed"] == 2
        sqls = [d["sql"] for d in captured]
        # 文件里的 ${d} 拿到 @loop 当前迭代值（延迟注入后再统一 render）
        assert "dt='v1'" in sqls[0]
        assert "dt='v2'" in sqls[1]
        assert "v1,v2" not in sqls[0]
        assert "v1,v2" not in sqls[1]
        # 标识符 KEY 映射在 bind 阶段已替换
        assert "tag='sfx'" in sqls[0]
        # _lazy 只登记普通文件变量
        assert job._lazy == set(["frag"])

    def test_quoted_token_mapping_replaces_whole_token(self, tmp_path):
        (tmp_path / "frag.sql").write_text(
            "select * from s where ds='{start_ds}';", encoding="utf-8")
        tpl = (
            "--@var {\n"
            "d <- '20260101';\n"
            "frag <~ 'frag.sql' "
            "'{start_ds}'=\"ds>='20251231'\";\n"
            "}\n"
            "--@loop day_loop(d) {\n"
            "${frag}\n"
            "}\n"
        )
        job = compile_text(tpl, path=str(tmp_path / "t.vsql"))
        rt = default_runtime()
        captured = []
        rt.run_statement = lambda sql, row_expect=None: None
        job.run(rt=rt, sink=captured.append)
        sqls = [d["sql"] for d in captured]
        # 带引号 token '{start_ds}' 连引号一起被映射文本替换
        assert "ds>='20251231'" in sqls[0]
        assert "'{start_ds}'" not in sqls[0]


# ---------------------------------------------------------------- G3

class TestG3LoopLimits(object):

    @staticmethod
    def _job(parallel):
        tail = " parallel_work_id=\"\"" if parallel else ""
        return compile_text(
            "--@var {\nd <- 'x';\n}\n--@loop L(d)%s {\nselect 1;\n}\n" % tail)

    @staticmethod
    def _ctx(job, n):
        ctx = job.eval_vars(default_runtime())
        ctx.put("d", ",".join(["d%d" % i for i in range(n)]))
        return ctx

    def test_serial_over_100_raises(self):
        job = self._job(False)
        with pytest.raises(VsqlError, match=r"超过 100 上限"):
            job.iterate(self._ctx(job, 101))

    def test_serial_100_ok(self):
        job = self._job(False)
        assert len(job.iterate(self._ctx(job, 100))) == 100

    def test_parallel_101_ok(self):
        job = self._job(True)
        assert len(job.iterate(self._ctx(job, 101))) == 101

    def test_parallel_5001_raises(self):
        job = self._job(True)
        with pytest.raises(VsqlError, match=r"超过 5000 上限"):
            job.iterate(self._ctx(job, 5001))


# ---------------------------------------------------------------- G4

class TestG4LiteralBraces(object):

    def test_double_braces_kept_literal_dollar_replaced(self):
        rt = default_runtime()
        out = rt.render("select '{{run_date}}' as a, '${run_date}' as b;",
                        {"run_date": "20260102"})
        assert out == "select '{run_date}' as a, '20260102' as b;"

    def test_dollar_escapes_still_work(self):
        rt = default_runtime()
        out = rt.render("$$X ${X} $$ {{Y}}", {"X": "1", "Y": "2"})
        assert out == "$X 1 $ {Y}"

    def test_end_to_end_emit_sql(self):
        tpl = ("--@var {\n"
               "run_date <- '20260102';\n"
               "}\n"
               "select '{{run_date}}' as a, '${run_date}' as b, "
               "'$${run_date}' as c;\n")
        job = compile_text(tpl)
        sql = job.emit_sql(default_runtime())
        assert "'{run_date}'" in sql    # {{ }} -> 字面 { }（无 $）
        assert "'20260102'" in sql      # ${run_date} 被替换
        assert "'${run_date}'" in sql   # $${X} -> 字面 ${X}


# ---------------------------------------------------------------- G5

class TestG5SeqBackfill(object):

    @staticmethod
    def _tpl(tmp_path, seg):
        p = tmp_path / "bf.vsql"
        p.write_text("--@var {\nd <- 'placeholder';\n}\n"
                     "--@loop day_loop(d) {\n%s\n}\n" % seg,
                     encoding="utf-8")
        return str(p)

    def test_day_list_closed_range(self):
        assert day_list("20260130", "20260202") == [
            "20260130", "20260131", "20260201", "20260202"]
        with pytest.raises(ValueError):
            day_list("20260202", "20260101")

    def test_seq_shard_by_env(self, tmp_path, monkeypatch):
        tpl = self._tpl(tmp_path, "select '${d}' as day;")
        monkeypatch.setattr(parallel_mod, "_psycopg2", None)   # mock import 失败
        monkeypatch.setenv("TOTAL_WORKERS", "2")
        monkeypatch.setenv("WORKER_INDEX", "1")
        captured = []
        monkeypatch.setattr(Runtime, "run_statement",
                            lambda self, sql, row_expect=None: captured.append(sql))
        r = run_backfill(tpl, "20260101", "20260104", loop_var="d", log=_noop)
        assert r["mode"] == "seq"
        # 4 组里 worker 1/2 只跑 groups[1::2]（20260102 / 20260104）
        assert r["items"] == 2
        assert r["states"] == {"COMPLETED": 2, "FAILED": 0}
        assert any("20260102" in s for s in captured)
        assert any("20260104" in s for s in captured)
        assert not any("20260101" in s for s in captured)
        assert not any("20260103" in s for s in captured)

    def test_seq_worker_index_out_of_range(self, tmp_path, monkeypatch):
        tpl = self._tpl(tmp_path, "select 1;")
        monkeypatch.setattr(parallel_mod, "_psycopg2", None)
        monkeypatch.setenv("TOTAL_WORKERS", "2")
        monkeypatch.setenv("WORKER_INDEX", "5")
        with pytest.raises(RuntimeError, match="WORKER_INDEX"):
            run_backfill(tpl, "20260101", "20260104", loop_var="d", log=_noop)

    def test_seq_failure_raises_runtime_error(self, tmp_path, monkeypatch):
        tpl = self._tpl(tmp_path, "select '${d}' as day;")
        monkeypatch.setattr(parallel_mod, "_psycopg2", None)
        monkeypatch.delenv("TOTAL_WORKERS", raising=False)
        monkeypatch.delenv("WORKER_INDEX", raising=False)

        def _boom(self, sql, row_expect=None):
            raise RuntimeError("boom")

        monkeypatch.setattr(Runtime, "run_statement", _boom)
        with pytest.raises(RuntimeError, match="4 个分组失败"):
            run_backfill(tpl, "20260101", "20260104", loop_var="d", log=_noop)

    def test_infer_loop_var_without_loop_var_arg(self, tmp_path, monkeypatch):
        """修复：省略 loop_var 时应取最外层普通 @loop，不能用 parallel_loop() 推断。"""
        tpl = self._tpl(tmp_path, "select '${d}' as day;")
        monkeypatch.setattr(parallel_mod, "_psycopg2", None)
        monkeypatch.delenv("TOTAL_WORKERS", raising=False)
        monkeypatch.delenv("WORKER_INDEX", raising=False)
        captured = []
        monkeypatch.setattr(Runtime, "run_statement",
                            lambda self, sql, row_expect=None: captured.append(sql))
        r = run_backfill(tpl, "20260101", "20260104", log=_noop)
        assert r["items"] == 4
        assert all(any(day in s for s in captured)
                   for day in ("20260101", "20260102", "20260103", "20260104"))
        assert not any("placeholder" in s for s in captured)

    def test_custom_loop_sep(self, tmp_path, monkeypatch):
        """修复：逐日值按 @loop 声明的分隔符拼接，硬编码逗号会让整串变单日。"""
        p = tmp_path / "bf_sep.vsql"
        p.write_text("--@var {\nd <- 'placeholder';\n}\n"
                     "--@loop day_loop(d, '|') {\nselect '${d}' as day;\n}\n",
                     encoding="utf-8")
        monkeypatch.setattr(parallel_mod, "_psycopg2", None)
        monkeypatch.delenv("TOTAL_WORKERS", raising=False)
        monkeypatch.delenv("WORKER_INDEX", raising=False)
        captured = []
        monkeypatch.setattr(Runtime, "run_statement",
                            lambda self, sql, row_expect=None: captured.append(sql))
        r = run_backfill(str(p), "20260101", "20260104", loop_var="d", log=_noop)
        assert r["items"] == 4
        assert sorted(captured) == sorted(
            ["select '20260101' as day", "select '20260102' as day",
             "select '20260103' as day", "select '20260104' as day"])

    def test_missing_loop_and_bad_var_raise(self, tmp_path, monkeypatch):
        """修复：无 @loop 或指定不存在的 loop_var 时应明确报错，不静默空跑。"""
        monkeypatch.setattr(parallel_mod, "_psycopg2", None)
        plain = tmp_path / "plain.vsql"
        plain.write_text("select 1;\n", encoding="utf-8")
        with pytest.raises(RuntimeError, match="没有 @loop"):
            run_backfill(str(plain), "20260101", "20260104", log=_noop)
        tpl = self._tpl(tmp_path, "select 1;")
        with pytest.raises(RuntimeError, match="不存在"):
            run_backfill(tpl, "20260101", "20260104", loop_var="nope", log=_noop)


# ---------------------------------------------------------------- G6

class FakeQ(object):
    """内存版 TaskQueue：协议对齐 run_parallel 的调用面。"""

    def __init__(self, dsn=None, tasks=None):
        self.items = []
        self.dones = []
        self._claimed = 0

    def ensure_table(self):
        pass

    def insert_items(self, run_key, tpl_path, groups, keep_days=30):
        for i, (vals, _segs) in enumerate(groups, 1):
            self.items.append((i, i, "item%d" % i, json.dumps(vals), 0, 1))
        return len(self.items)

    def reclaim_stale(self, run_key, stale_min):
        return 0

    def claim(self, run_key, engine_id):
        if self._claimed >= len(self.items):
            return None
        row = self.items[self._claimed]
        self._claimed += 1
        return row

    def start_heartbeat(self, task_id):
        pass

    def done(self, task_id, ok, err=None, rows=None):
        self.dones.append((task_id, ok))

    def stop_heartbeat(self):
        pass

    def pending_count(self, run_key):
        return len(self.items) - self._claimed

    def summary(self, run_key):
        return {"COMPLETED": sum(1 for _t, ok in self.dones if ok)}

    def failures(self, run_key, limit=10):
        return []

    def close(self):
        pass


class TestG6ParallelCtxMapping(object):

    def test_run_parallel_with_ctx_renders_mapping_template(
            self, tmp_path, monkeypatch):
        (tmp_path / "inc.sql").write_text(
            "select * from s where ds='{start_ds}' and flag='{{keep}}';",
            encoding="utf-8")
        tpl = (
            "--@var {\n"
            "p <~ 'inc.sql' "
            "'{start_ds}'=\"date_format(date_sub('${run_date}',1),'yyyyMMdd')\";\n"
            "}\n"
            "--@loop day_loop(run_date) parallel_work_id=\"\" {\n"
            "${p}\n"
            "}\n"
        )
        job = compile_text(tpl, path=str(tmp_path / "t.vsql"))
        rt = default_runtime()
        ctx = job.eval_vars(rt)                  # 方案A：先 eval 拿到 lazy 文件内容
        ctx.put("run_date", "20260101,20260102")  # 再注入循环变量（run_parallel ctx= 路径）

        captured = []
        monkeypatch.setattr(Runtime, "run_statement",
                            lambda self, sql, row_expect=None: captured.append(sql))
        monkeypatch.setattr(parallel_mod, "TaskQueue", FakeQ)
        r = run_parallel(job, rt, "k0" * 12, "eng-1", ctx=ctx,
                         poll=0, stale_min=1, log=_noop)

        assert r["items"] == 2
        assert r["failed"] == 0
        assert r["states"]["COMPLETED"] == 2
        assert len(captured) == 2
        # 映射值里的 ${run_date} 拿到 @loop 当前迭代值
        assert "date_format(date_sub('20260101',1),'yyyyMMdd')" in captured[0]
        assert "date_format(date_sub('20260102',1),'yyyyMMdd')" in captured[1]
        # G4 联动：文件内容里的 {{keep}} 保留字面
        assert "flag='{keep}'" in captured[0]


# ---------------------------------------------------------------- G7

class _FakeCursor(object):

    def __init__(self, store):
        self._store = store
        self._rows = []

    def execute(self, sql, params=None):
        s = sql.strip().lower()
        if "group by 1" in s:
            self._rows = self._store["summary"]
        elif "state='failed'" in s:
            self._rows = self._store["failures"]
        else:
            self._rows = []

    def fetchall(self):
        return self._rows

    def close(self):
        pass


class _FakeConn(object):

    def __init__(self):
        self.store = {
            "summary": [("COMPLETED", 8), ("FAILED", 2)],
            "failures": [(3, "item3", "boom\nline2"), (7, "item7", "meh")],
        }

    def cursor(self):
        return _FakeCursor(self.store)

    def commit(self):
        pass


class _FakePG(object):

    @staticmethod
    def connect(dsn):
        return _FakeConn()


class TestG7ExportCsv(object):

    def test_export_summary_and_failures(self, tmp_path, monkeypatch):
        monkeypatch.setattr(parallel_mod, "_psycopg2", _FakePG)
        q = TaskQueue(dsn="virtual")
        out = tmp_path / "mon.csv"
        n = q.export_csv("k0" * 12, str(out))
        assert n == 2
        import csv as _csv
        with open(str(out), "r", encoding="utf-8-sig", newline="") as f:
            rows = list(_csv.reader(f))
        assert rows[0] == ["section", "state", "item_no", "item_name", "detail"]
        assert ["summary", "COMPLETED", "", "", "8"] in rows
        assert ["summary", "FAILED", "", "", "2"] in rows
        assert ["failure", "FAILED", "3", "item3", "boom\nline2"] in rows
        assert rows[-1] == ["failure", "FAILED", "7", "item7", "meh"]
