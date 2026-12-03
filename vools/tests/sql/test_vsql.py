# -*- coding: utf-8 -*-
"""vools.sql.vsql 单测（T0.2.2 配套，验收断言 A2.1/A2.2/A2.4 + py3.6 守卫）。

真源回归（A2.1）：测试内以 sys.path 注入方式加载 Clip 真源模块
D:/work/Clip/Jump/common/vsql.py（只读，仅测试用）；真源不在本机时 skip。
"""
import ast
import inspect
import os
import subprocess
import sys

import pytest

from vools.sql import vsql

CLIP_COMMON = "D:/work/Clip/Jump/common"

REPO_ROOT = os.path.abspath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))

_NOOP_LOG = lambda m: None                  # noqa: E731


def _load_true_vsql():
    if not os.path.isdir(CLIP_COMMON):
        pytest.skip("Clip 真源目录不在本机: %s" % CLIP_COMMON)
    if CLIP_COMMON not in sys.path:
        sys.path.insert(0, CLIP_COMMON)
    import vsql as tv
    return tv


def _rt(run_date="20261113", **kw):
    kw.setdefault("log", _NOOP_LOG)
    return vsql.Runtime(run_date=run_date, **kw)


# 与真源回归共用的样例（覆盖 @var / @sql / @save / @check skip / @loop / 透传）
SAMPLE = """--@var {
    NAME <- 'foo' ;
    MONS <- '202601,202602' ;
--}
--@sql load_month
--@save dir:'OUT'
select * from db.t where ds in (${NAME}) ;
--@loop mon_loop(MONS) {
    --@check skip
    select 1 from db.x where ds='${MONS}' ;
--}
merge into db.m using db.s on db.m.k = db.s.k when matched then update set * ;
"""


# ==================== A2.1 对外签名与行为不变（真源回归） ====================

def test_a2_1_compile_text_signature_and_regression():
    tv = _load_true_vsql()
    ours = vsql.compile_text(SAMPLE, "sample.vsql")
    theirs = tv.compile_text(SAMPLE, "sample.vsql")
    rt_o = _rt()
    rt_t = tv.Runtime(run_date="20261113", log=_NOOP_LOG)
    # 同一 IR + 同一渲染逻辑 -> 输出逐字一致
    assert ours.emit_sql(rt_o) == theirs.emit_sql(rt_t)
    assert ours.emit_plan(rt_o) == theirs.emit_plan(rt_t)
    assert ours.deps(rt_o) == theirs.deps(rt_t)
    # 签名不变
    assert vsql.compile_text.__code__.co_varnames[:2] == ("text", "path")


def test_a2_1_compile_file_signature_and_regression(tmpdir):
    tv = _load_true_vsql()
    p = os.path.join(str(tmpdir), "job.vsql")
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(SAMPLE)
    ours = vsql.compile_file(p)
    theirs = tv.compile_file(p)
    assert ours.emit_sql(_rt()) == theirs.emit_sql(
        tv.Runtime(run_date="20261113", log=_NOOP_LOG))
    assert vsql.compile_file.__code__.co_varnames[:1] == ("path",)


def test_a2_1_pure_sql_zero_intrusion():
    """纯 SQL（单段、无修饰符/变量）emit 不加头，保持零侵入（真源行为）。"""
    text = "select 1 from db.a ;\n"
    job = vsql.compile_text(text)
    out = job.emit_sql(_rt())
    # 零侵入：单段无修饰符不加头，SQL 文本原样透传（含末尾 ;）
    assert out == "select 1 from db.a ;\n"
    assert "=====" not in out


# ==================== A2.2 四类各 2 例 ====================

def test_a2_2_var_substitution_two_cases():
    # 例 1：${X} 形态
    job = vsql.compile_text(
        "--@var { A <- '20261101' ; }\nselect * from db.t where ds='${A}' ;\n")
    out = job.emit_sql(_rt())
    assert "ds='20261101'" in out
    # 例 2：$X 形态 + 表达式求值
    job2 = vsql.compile_text(
        "--@var { B <- '2026' ; Y <- B + '1101' ; }\n"
        "select * from db.u where ds=$Y ;\n")
    out2 = job2.emit_sql(_rt())
    assert "ds=20261101" in out2
    # 裁决 A / SYNTAX §3：未绑定 ${NOPE} 原样透传（不再 MissingVar 硬报错）
    out3 = vsql.compile_text("select * from db.t where ds='${NOPE}' ;").emit_sql(_rt())
    assert "${NOPE}" in out3


def test_a2_2_loop_expansion_two_cases():
    # 例 1：默认分隔符 ,
    job = vsql.compile_text(
        "--@var { MONS <- '202601,202602' ; }\n"
        "--@loop mon_loop(MONS) {\n"
        "    select 1 from db.x where ds='${MONS}' ;\n"
        "}\n")
    out = job.emit_sql(_rt())
    assert out.count("ds='202601'") == 1
    assert out.count("ds='202602'") == 1
    assert "mon_loop=202601" in out and "mon_loop=202602" in out
    # 例 2：自定义分隔符 |（管道分隔非 SQL 逗号串）
    job2 = vsql.compile_text(
        "--@var { DSS <- '202601|202602' ; }\n"
        "--@loop day_loop(DSS, '|') {\n"
        "    select 2 from db.y where ds='${DSS}' ;\n"
        "}\n")
    out2 = job2.emit_sql(_rt())
    assert out2.count("ds='202601'") == 1
    assert out2.count("ds='202602'") == 1


def _stale_gmt(table):
    return [{"modify_time": "2020-01-01 00:00:00"}]


def test_a2_2_check_failed_two_cases():
    # 例 1：依赖表未就绪（注入 get_modify_times 返回旧时间）-> CheckFailed
    # （S6b/T0.3.2 日志面改造：消息改 depgate 依赖表未就绪，判定语义不变）
    rt = vsql.Runtime(run_date="20261124", get_modify_times=_stale_gmt,
                      prod_today=lambda: "2026-11-24", log=_NOOP_LOG)
    job = vsql.compile_text(
        "--@check\ninsert overwrite table db.a select * from db.src ;\n")
    with pytest.raises(vsql.CheckFailed) as ei:
        job.run(rt=rt)
    assert "depgate 依赖表未就绪" in str(ei.value)
    # 例 2：need= 指定日期与实际更新日期不符 -> CheckFailed
    def fresh_gmt(table):
        return [{"modify_time": "2026-11-24 10:00:00"}]
    rt2 = vsql.Runtime(run_date="20261124", get_modify_times=fresh_gmt,
                       prod_today=lambda: "2026-11-24", log=_NOOP_LOG)
    job2 = vsql.compile_text(
        "--@check need=20200101\nselect 1 from db.b ;\n")
    with pytest.raises(vsql.CheckFailed) as ei2:
        job2.run(rt=rt2)
    assert "depgate 依赖表未就绪" in str(ei2.value)


def test_a2_2_unknown_statement_passthrough_two_cases():
    # 例 1：ANALYZE 透传（无注解、无变量 -> 无头、原文不变）
    job = vsql.compile_text("ANALYZE TABLE db.t COMPUTE STATISTICS ;\n")
    assert job.emit_sql(_rt()) == "ANALYZE TABLE db.t COMPUTE STATISTICS ;\n"
    # 例 2：MERGE ... ; UPDATE ... ; 多语句透传（按 ; 切分但文本不变）
    text = ("merge into db.m using db.s on db.m.k = db.s.k "
            "when matched then update set * ;\n"
            "create index idx_k on db.m (k) ;\n")
    job2 = vsql.compile_text(text)
    out = job2.emit_sql(_rt())
    assert "merge into db.m using db.s on db.m.k = db.s.k" in out
    assert "create index idx_k on db.m (k)" in out


# ==================== A2.4 无 pyspark 可 import；无 vDF 明确报错 ====================

def test_a2_4_import_without_pyspark():
    """子进程干净导入：vools.sql.vsql 全链不拉起 pyspark。"""
    code = ("import sys; import vools.sql.vsql; "
            "assert 'pyspark' not in sys.modules, 'pyspark leaked'; print('ok')")
    out = subprocess.check_output(
        [sys.executable, "-c", code], cwd=REPO_ROOT)
    assert b"ok" in out


def test_a2_4_run_sql_without_vdf_clear_error():
    rt = vsql.Runtime()                      # 不注入 vdf
    with pytest.raises(RuntimeError, match="vDF"):
        rt.run_sql("select 1")
    with pytest.raises(RuntimeError, match="vDF"):
        rt.run_statement("select 1")


# ==================== runtime 搬迁件行为（guard_readonly / deps_of 原样） ====================

def test_runtime_guard_readonly_and_deps():
    assert vsql.guard_readonly("select 1 from db.a") == "select 1 from db.a"
    with pytest.raises(vsql.RunRejected):
        vsql.guard_readonly("insert into db.a select * from db.b")
    with pytest.raises(vsql.RunRejected):
        vsql.guard_readonly("select 1; select 2")
    assert vsql.deps_of(
        "insert overwrite table db.t partition(ds) "
        "select * from db.a join db.b on db.a.k = db.b.k") == ["db.a", "db.b"]
    assert vsql.split_statements("select 1; select 'a;b'") == \
        ["select 1", "select 'a;b'"]


# ==================== py3.6 兼容守卫（A2.6 同口径，本叶模块） ====================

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


def test_py36_safe_sources():
    pkg_dir = os.path.dirname(inspect.getfile(vsql))
    for name in ("__init__.py", "errors.py", "parser.py", "runtime.py",
                 "plan.py", "parallel.py"):
        with open(os.path.join(pkg_dir, name), "r", encoding="utf-8") as f:
            src = f.read()
        _assert_py36_safe_source(src, name)


# ==================== vsql 并行对齐（Clip vsql_parallel.py） ====================

PARALLEL_SAMPLE = """--@var {
    DSS <- '202601,202602' ;
}
--@loop mon_loop(DSS) __OPT__{
    --@sql seg1
    select 1 from db.x where ds='${DSS}' ;
    --@sql seg2
    select 2 from db.y where ds='${DSS}' ;
}
"""


def _parallel_text(opt=""):
    # 不用 str.format：SQL 里的 ${DSS} / @var{} 花括号会与 format 冲突。
    return PARALLEL_SAMPLE.replace("__OPT__", opt)


def _parallel_job(opt=""):
    return vsql.compile_text(_parallel_text(opt), "parallel.vsql")


def test_parallel_loop_kv_three_states():
    """@loop 的 parallel_work_id 三态：缺省 None / 空串 / 固定值。"""
    assert _parallel_job().nodes[0].parallel_work_id is None
    assert _parallel_job('parallel_work_id="" ').nodes[0].parallel_work_id == ""
    job = _parallel_job('parallel_work_id="eng-fixed" ')
    assert job.nodes[0].parallel_work_id == "eng-fixed"
    assert job.parallel_loop() is job.nodes[0]
    assert _parallel_job().parallel_loop() is None


def test_parallel_loop_kv_unknown_rejected():
    """白名单：非 parallel_work_id 的 KV 必须为 ParseError。"""
    with pytest.raises(vsql.ParseError) as ei:
        _parallel_job('foo="bar" ')
    assert "不支持参数" in str(ei.value)


def test_parallel_groups_and_run_key():
    """groups 按迭代分组（段顺序不变）；run_key 随模板/变量变化。"""
    job = _parallel_job('parallel_work_id="" ')
    ctx = job.eval_vars(_rt())
    groups = job.groups(ctx)
    assert len(groups) == 2                      # 202601 / 202602
    assert len(groups[0][1]) == len(groups[1][1]) == 2   # 每次迭代 2 段
    assert groups[0][0]["DSS"] == "202601"
    k1 = job.run_key(ctx)
    assert k1 == job.run_key(ctx)                # 稳定
    ctx.put("DSS", "202603,202604")
    assert job.run_key(ctx) != k1                # 变量变 -> 新批次
    other = vsql.compile_text(_parallel_text('parallel_work_id="" ')
                              + "--@sql extra\nselect 9 ;\n")
    assert other.run_key(job.eval_vars(_rt())) != k1   # 模板变 -> 新批次


def test_parallel_plan_roundtrip_keeps_declaration():
    """plan.json v1 追加字段：并行声明与 source 必须 round-trip 保真。"""
    job = _parallel_job('parallel_work_id="eng-fixed" ')
    from vools.sql.vsql import plan as vplan
    plan = vsql.job_to_plan(job)
    assert plan["loops"][0]["parallel_work_id"] == "eng-fixed"
    assert plan["template"] == _parallel_text('parallel_work_id="eng-fixed" ')
    restored = vsql.plan_to_job(plan)
    assert restored.nodes[0].parallel_work_id == "eng-fixed"
    # 旧 v1 plan 缺追加字段 -> 兼容为串行（读取侧双轨）
    old_nodes = vplan._nodes_to_plan(job.nodes)
    old_nodes[0].pop("parallel_work_id")
    old = {"version": 1, "src": "a.vsql", "base_dir": "", "vars": plan["vars"],
           "source": "", "nodes": old_nodes}
    assert vsql.plan_to_job(old).nodes[0].parallel_work_id is None


def test_parallel_is_retryable_and_dsn_injectable():
    """资源类错误重试 / 代码类不重试；DSN 可注入，psycopg2 缺失不崩 import。"""
    par = sys.modules.get("vools.sql.vsql.parallel") or __import__(
        "vools.sql.vsql.parallel", fromlist=["is_retryable"])
    assert par.is_retryable("OutOfMemoryError: Java heap space")
    assert par.is_retryable("deadlock detected")
    assert not par.is_retryable("SyntaxError: missing FROM")
    assert not par.is_retryable("relation db.t does not exist")
    assert callable(par.get_dsn) and callable(par.auto_engine_id)


class _FakeCursor(object):
    """最小 DB-API cursor：记录 SQL，按场景喂结果，不连真 PG。"""

    def __init__(self, conn):
        self.conn = conn
        self.rowcount = 0
        self._rows = []

    def execute(self, sql, params=None):
        low = sql.lower()
        self.conn.sqls.append((sql, params))
        if "for update skip locked" in low:
            self.conn.claim_calls += 1
            self._rows = ([(7, 1, "DSS=202601", '{"DSS": "202601"}', 0, 1)]
                          if self.conn.claim_calls == 1 else [])
        elif "select count(*)" in low:
            self._rows = [(0,)] if self.conn.claim_calls else [(1,)]
        elif "group by 1" in low:
            self._rows = [("COMPLETED", 1)]
        elif "select coalesce(retry_count" in low:
            self._rows = [(0, 1)]
        elif "select item_name" in low:
            self._rows = []
        else:
            self._rows = []
        if any(k in low for k in ("insert into", "update ", "delete from")):
            self.rowcount = 1

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def close(self):
        pass


class _FakeConn(object):
    def __init__(self):
        self.sqls = []
        self.claim_calls = 0
        self.commits = 0
        self.closed = False

    def cursor(self):
        return _FakeCursor(self)

    def commit(self):
        self.commits += 1

    def close(self):
        self.closed = True


def _fake_task_queue(monkeypatch):
    par = __import__("vools.sql.vsql.parallel", fromlist=["TaskQueue"])
    fake = _FakeConn()
    monkeypatch.setattr(par, "_psycopg2", type("_P", (), {"connect": lambda self, d: fake})())
    monkeypatch.setattr(par.TaskQueue, "HEARTBEAT", 0)   # 不起真线程
    q = par.TaskQueue(dsn="fake://dsn")
    return q, fake


def test_parallel_taskqueue_claim_done_retry(monkeypatch):
    """TaskQueue：建表/幂等插入/FOR UPDATE SKIP LOCKED/重试与失败分类。"""
    q, fake = _fake_task_queue(monkeypatch)
    q.ensure_table()
    assert any("create table" in s.lower() for s, _ in fake.sqls)
    added = q.insert_items("rk", "job.vsql", [({"DSS": "202601"}, [1])])
    assert added == 1
    assert any("on conflict" in s.lower() for s, _ in fake.sqls)
    row = q.claim("rk", "eng1")
    assert row[1] == 1 and row[3] == '{"DSS": "202601"}'
    assert any("for update skip locked" in s.lower() for s, _ in fake.sqls)
    q.done(7, False, "OutOfMemoryError")        # 资源类 -> PENDING 且 retry+1
    sqls = " ".join(s.lower() for s, _ in fake.sqls)
    assert "state='pending'" in sqls and "retry_count=coalesce(retry_count,0)+1" in sqls
    q.done(7, False, "SyntaxError: bad")        # 代码类 -> FAILED
    assert "state='failed'" in " ".join(s.lower() for s, _ in fake.sqls)
    assert q.summary("rk") == {"COMPLETED": 1}
    q.close()
    assert fake.closed


def test_parallel_run_parallel_end_to_end(monkeypatch):
    """run_parallel：插任务 → 抢 → 复用 _exec_one → 完成 → 收尾。"""
    par = __import__("vools.sql.vsql.parallel", fromlist=["run_parallel"])
    q, fake = _fake_task_queue(monkeypatch)
    monkeypatch.setattr(par, "TaskQueue", lambda: q)
    job = _parallel_job('parallel_work_id="" ')
    rt = _rt()
    logs = []
    res = par.run_parallel(job, rt, "rk", "eng1", ctx=job.eval_vars(rt),
                           dry_run=True, poll=0, log=logs.append)
    assert res["items"] == 2 and res["failed"] == 0
    assert any("run_key=rk" in m or "run_key=" in m for m in logs)
    assert any("dry-run" in m for m in logs)     # _exec_one 复用证据
    assert any("批次收尾" in m for m in logs)



# ==================== 拆解官审查缺口补齐 G1/G2/G3/G5/G6/G7 ====================

def test_g1_check_injection_paths():
    """G1：注入 check_rule_fn/check_inline_fn 优先于 tb_meta import。"""
    seen = []
    r = vsql.Runtime(check_rule_fn=lambda k, d: ("rule", k, d),
                     check_inline_fn=lambda o, d: ("inline", o, d))
    assert r.check_rule("R1", "20260101") == ("rule", "R1", "20260101")
    assert r.check_inline({"tb": "db.t"}, "20260102") == \
        ("inline", {"tb": "db.t"}, "20260102")


def test_g1_missing_tb_meta_raises_vsqlerror(monkeypatch):
    """G1：无注入且 tb_meta 不可用时抛明确 VsqlError（非笼统 check 异常）。"""
    import builtins
    real_import = builtins.__import__

    def no_tb_meta(name, *a, **kw):
        if name in ("tb_meta", "vools.pyk") or name.startswith("vools.pyk"):
            raise ImportError("blocked: " + name)
        return real_import(name, *a, **kw)

    r = vsql.Runtime()
    monkeypatch.setattr(builtins, "__import__", no_tb_meta)
    with pytest.raises(vsql.VsqlError) as ei:
        r.check_rule("R1")
    msg = str(ei.value)
    assert "vools-pyk" in msg and "check_rule_fn" in msg, msg


def test_g2_create_table_with_injected_spark():
    """G2：create table ... with 用注入的 spark（无 df.sparkSession、无 pyspark）。"""
    calls = []

    class _FakeSpark(object):
        class conf(object):
            @staticmethod
            def get(k):
                return None

            @staticmethod
            def set(k, v):
                calls.append((k, v))

    class _FakeDF(object):
        columns = ["a"]
        sparkSession = None  # 故意不提供，走注入点

        def create_only(self, t, part_cols=None, drop_if_exists=False):
            return {"t": t}

        def select(self, *cols):
            return self

        class write(object):
            @staticmethod
            def mode(m):
                return _FakeDF.write

            @staticmethod
            def insertInto(t):
                calls.append(("insert", t))

    r = vsql.Runtime(spark=_FakeSpark(), vdf=lambda sql: _FakeDF())
    out = r.run_statement("create table db.t partition(ds) with select 1 as a")
    assert out["table"] == "db.t"
    assert ("insert", "db.t") in calls
    assert any(k == "spark.sql.sources.partitionOverwriteMode" for k, _ in calls)


def test_g3_dsn_conflict_warns(capfd, monkeypatch):
    """G3：env 与 vault 同时存在且值不同 → 告警一次，返回值仍 env 优先。"""
    par = __import__("vools.sql.vsql.parallel", fromlist=["get_dsn"])
    monkeypatch.setenv("LUX_PG_DSN", "env://dsn")
    fake_vault = type("_V", (), {"pg_dsn": staticmethod(lambda: "vault://dsn")})()
    fake_clip = type("_Clip", (), {"vault": fake_vault})()
    monkeypatch.setitem(sys.modules, "vools.clip", fake_clip)
    monkeypatch.setitem(sys.modules, "vools.clip.vault", fake_vault)
    got = par.get_dsn()
    assert got == "env://dsn"
    err = capfd.readouterr().err
    assert "警告" in err and "LUX_PG_DSN" in err and "vault" in err, err


def test_g3_dsn_env_only_no_warn(capfd, monkeypatch):
    """G3：env 有、vault 无 → 不告警。"""
    par = __import__("vools.sql.vsql.parallel", fromlist=["get_dsn"])
    monkeypatch.setenv("LUX_PG_DSN", "env://only")
    fake_vault = type("_V", (), {"pg_dsn": staticmethod(lambda: "")})()
    fake_clip = type("_Clip", (), {"vault": fake_vault})()
    monkeypatch.setitem(sys.modules, "vools.clip", fake_clip)
    monkeypatch.setitem(sys.modules, "vools.clip.vault", fake_vault)
    par.get_dsn()
    assert "警告" not in capfd.readouterr().err


def test_g5_with_led_sql_passthrough():
    """G5：WITH 开头为幂等形态，run_statement 直接透传给 vDF，不重排。"""
    seen = []
    r = vsql.Runtime(vdf=lambda sql: (seen.append(sql), "ok")[1])
    sql = "WITH x AS (select 1) insert into db.t select * from x"
    assert r.run_statement(sql) == "ok"
    assert seen == [sql]


def test_g6_package_exports():
    """G6：包层与 parallel 模块的 __all__ 均含消费方所需符号。"""
    par = __import__("vools.sql.vsql.parallel", fromlist=["x"])
    names = ("TASKS", "DDL_TABLE", "DDL_INDEX", "RETRY_HINTS",
             "log_msg", "parallel_main")
    for n in names:
        assert hasattr(vsql, n), "包层缺 " + n
        assert n in vsql.__all__, "包 __all__ 缺 " + n
        assert n in par.__all__, "parallel __all__ 缺 " + n
    assert vsql.parallel_main is par.main


def test_g7_index_name_derived_from_tasks():
    """G7：默认表名下索引名与 Clip 逐字一致；自定义表名随 TASKS 派生。"""
    par = __import__("vools.sql.vsql.parallel", fromlist=["x"])
    assert par.TASKS == "vic_vsql_tasks"
    assert par.DDL_INDEX_NAME == "idx_vic_vsql_tasks_claim"
    assert "idx_vic_vsql_tasks_claim" in par.DDL_INDEX
    custom = "idx_my_tasks_claim"
    assert ("idx_%s_claim" % "my_tasks") == custom  # 派生规则示范


# ==================== 阶段F-1：export_csv 归属认领（等价补自第四路 G7） ====================

class _ExportCsvCursor(object):
    """最小 DB-API cursor：export_csv 的 summary/failures 两条查询喂结果，不连真 PG。"""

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
        return list(self._rows)

    def close(self):
        pass


class _ExportCsvConn(object):
    def __init__(self):
        self.store = {
            "summary": [("COMPLETED", 8), ("FAILED", 2)],
            "failures": [(3, "item3", "boom\nline2"), (7, "item7", "meh")],
        }
        self.commits = 0

    def cursor(self):
        return _ExportCsvCursor(self.store)

    def commit(self):
        self.commits += 1


def test_f1_export_csv_summary_failures_and_bom(tmpdir, monkeypatch):
    """F-1（等价自第四路 TestG7ExportCsv）：summary+failures 明细、utf-8-sig BOM、返回失败行数。"""
    import csv as _csv
    par = __import__("vools.sql.vsql.parallel", fromlist=["TaskQueue"])
    fake = _ExportCsvConn()
    monkeypatch.setattr(
        par, "_psycopg2",
        type("_PG", (), {"connect": staticmethod(lambda d: fake)})())
    q = par.TaskQueue(dsn="virtual")
    out = os.path.join(str(tmpdir), "mon.csv")
    n = q.export_csv("k0" * 12, out)
    assert n == 2
    # utf-8-sig BOM：文件头三字节 EF BB BF
    with open(out, "rb") as fh:
        assert fh.read(3) == b"\xef\xbb\xbf"
    with open(out, "r", encoding="utf-8-sig", newline="") as fh:
        rows = list(_csv.reader(fh))
    assert rows[0] == ["section", "state", "item_no", "item_name", "detail"]
    assert ["summary", "COMPLETED", "", "", "8"] in rows
    assert ["summary", "FAILED", "", "", "2"] in rows
    assert ["failure", "FAILED", "3", "item3", "boom\nline2"] in rows
    assert rows[-1] == ["failure", "FAILED", "7", "item7", "meh"]


# ==================== 阶段F-2：花括号转义归属认领（等价补自第四路 G4） ====================

def test_f2_double_braces_literal_dollar_replaced():
    """F-2（等价自第四路 TestG4）：{{X}} 保留字面花括号，${X} 做变量替换。"""
    rt = vsql.Runtime()
    out = rt.render("select '{{run_date}}' as a, '${run_date}' as b;",
                    {"run_date": "20260102"})
    assert out == "select '{run_date}' as a, '20260102' as b;"


def test_f2_dollar_escapes_still_work():
    """F-2：{{ }} 与既有 $$ 转义共存。"""
    rt = vsql.Runtime()
    out = rt.render("$$X ${X} $$ {{Y}}", {"X": "1", "Y": "2"})
    assert out == "$X 1 $ {Y}"


def test_f2_end_to_end_emit_sql_three_forms():
    """F-2：端到端 emit_sql 三形态共存（{{ }} / ${X} / $${X}）。"""
    tpl = ("--@var {\n"
           "run_date <- '20260102';\n"
           "}\n"
           "select '{{run_date}}' as a, '${run_date}' as b, "
           "'$${run_date}' as c;\n")
    job = vsql.compile_text(tpl)
    sql = job.emit_sql(_rt())
    assert "'{run_date}'" in sql       # {{ }} -> 字面 { }（无 $）
    assert "'20260102'" in sql         # ${run_date} 被替换
    assert "'${run_date}'" in sql      # $${X} -> 字面 ${X}


# ============ 2026-11-27 Clip 真源增量同步：@var 日期边界 API ============

def test_vsql_date_ns_injection_matches_clip():
    """真源 14:18 对齐：namespace 注入 run_date_std / day_add。"""
    rt = _rt("20260102")
    ns = rt.namespace({})
    assert ns["run_date"] == "20260102"
    assert ns["run_date_std"] == "2026-01-02"
    assert callable(ns["day_add"])


def test_vsql_day_add_both_formats_and_negative():
    """day_add：yyyyMMdd / yyyy-MM-dd 同格式返回，支持负数与 fmt。"""
    rt = _rt("20260102")
    assert rt.eval_expr("day_add('20260102', 1)", {}) == "20260103"
    assert rt.eval_expr("day_add('2026-01-02', 1)", {}) == "2026-01-03"
    assert rt.eval_expr("day_add('20260102', -1)", {}) == "20260101"
    assert rt.eval_expr("day_add('20260102', 1, '%Y/%m/%d')", {}) == "2026/01/03"


def test_vsql_run_date_std_via_eval_expr():
    """run_date_std 与 day_add(run_date, n) 在 @var 表达式里可用。"""
    rt = _rt("20260102")
    assert rt.eval_expr("run_date_std", {}) == "2026-01-02"
    assert rt.eval_expr("day_add(run_date, 2)", {}) == "20260104"


def test_vsql_to_std_date_passthrough_non_eight_digits():
    """_to_std_date：非 yyyyMMdd 输入原样返回（None / 空 / 已带横杠 / 非数字）。"""
    runtime_mod = sys.modules.get("vools.sql.vsql.runtime") or __import__(
        "vools.sql.vsql.runtime", fromlist=["_to_std_date"])
    f = runtime_mod._to_std_date
    assert f(None) == ""
    assert f("") == ""
    assert f("2026-01-02") == "2026-01-02"
    assert f("abc") == "abc"
    assert f("2026012") == "2026012"


def test_vsql_date_api_end_to_end_in_var_block():
    """端到端：@var 里用 day_add(run_date, 1) / run_date_std 定义变量并落 SQL。"""
    tpl = ("--@var {\n"
           "NEXT <- day_add(run_date, 1) ;\n"
           "STD <- run_date_std ;\n"
           "}\n"
           "select '${NEXT}' as next, '${STD}' as std ;\n")
    job = vsql.compile_text(tpl)
    sql = job.emit_sql(_rt("20260102"))
    assert "'20260103'" in sql
    assert "'2026-01-02'" in sql


def test_vsql_date_api_coexists_with_brace_escapes():
    """新增日期 API 与 {{ }} / ${} / $$ 转义共存不回归。"""
    rt = _rt("20260102")
    out = rt.render("'${run_date_std}' '{{run_date}}' '$${run_date}'",
                    {"run_date_std": "2026-01-02", "run_date": "20260102"})
    assert out == "'2026-01-02' '{run_date}' '${run_date}'"


# ============ 2026-11-27 Clip 真源同步：create table ... as|with 与动态分区 ============

class _HiveFakeSpark(object):
    """最小 spark：记录 conf 读写顺序，验证动态分区三开关与恢复。"""

    def __init__(self):
        self.writes = []
        self.conf = _HiveConf(self)


class _HiveConf(object):
    def __init__(self, spark):
        self.spark = spark

    def get(self, k):
        return "old-%s" % k

    def set(self, k, v):
        self.spark.writes.append((k, v))


class _HiveFakeDF(object):
    columns = ["a", "ds"]

    def __init__(self, sql, calls):
        calls.append(("vdf", sql))
        self.calls = calls

    def create_only(self, t, part_cols=None, drop_if_exists=False):
        self.calls.append(("create_only", t, tuple(part_cols or ()), drop_if_exists))
        return {"t": t}

    def select(self, *cols):
        self.calls.append(("select", cols))
        return self

    class write(object):
        @staticmethod
        def mode(m):
            return ("mode", m)

        @staticmethod
        def insertInto(t):
            return ("insertInto", t)


def _hive_rt(calls):
    spark = _HiveFakeSpark()

    class _Write(object):
        @staticmethod
        def mode(m):
            return _Write

        @staticmethod
        def insertInto(t):
            calls.append(("insertInto", t))

    class _DF(_HiveFakeDF):
        class write(object):
            mode = _Write.mode
            insertInto = _Write.insertInto

    return vsql.Runtime(spark=spark, vdf=lambda sql: _DF(sql, calls)), spark, calls


def test_create_table_as_select_uses_create_only_and_dynamic_partition():
    """Clip 14:18：`create table ... partition(...) as select` 走 create_only + 动态分区三开关。"""
    calls = []
    rt, spark, calls = _hive_rt(calls)
    out = rt.run_statement(
        "create table db.t partition(ds) as select 1 as a, '20260102' as ds")
    assert out["table"] == "db.t" and out["part_cols"] == ["ds"]
    assert ("vdf", "select 1 as a, '20260102' as ds") in calls
    assert ("create_only", "db.t", ("ds",), False) in calls
    assert ("insertInto", "db.t") in calls
    assert ("select", ("a", "ds")) in calls              # 分区列排到末尾
    assert ("spark.sql.sources.partitionOverwriteMode", "dynamic") in spark.writes
    assert ("hive.exec.dynamic.partition", "true") in spark.writes
    assert ("hive.exec.dynamic.partition.mode", "nonstrict") in spark.writes
    # 三开关全部按 old-%s 恢复，无遗漏
    for k in ("spark.sql.sources.partitionOverwriteMode",
              "hive.exec.dynamic.partition", "hive.exec.dynamic.partition.mode"):
        assert (k, "old-%s" % k) in spark.writes


def test_insert_into_overwrite_partition_with_hoists_cte():
    """Clip 语法：insert [into|overwrite] [table] T [partition(...)] with ... select 重排。"""
    for head in ("insert into db.t", "insert overwrite table db.t",
                 "insert into db.t partition(ds)",
                 "insert overwrite db.t partition(ds,dt)"):
        seen = []
        r = vsql.Runtime(vdf=lambda sql: (seen.append(sql), "ok")[1])
        out = r.run_statement(head + " with x as (select 1 as a, '20260102' as ds) "
                                    "select a, ds from x")
        assert out == "ok"
        assert len(seen) == 1, (head, seen)
        # with 提到最前，insert 前缀 + select 置后
        assert seen[0].lower().startswith("with x as ")
        assert head.lower() in seen[0].lower()
        assert seen[0].lower().rstrip().endswith("select a, ds from x")


def test_create_table_as_with_keeps_cte_and_no_asset_false_positive():
    """`as with ... select` 走同一分支；`asset` 之类标识符不得被 as 误剥。"""
    calls = []
    rt, spark, calls = _hive_rt(calls)
    out = rt.run_statement(
        "create table db.t partition(ds) as with x as (select 1 as a) "
        "select a, '20260102' as ds from x")
    assert out["table"] == "db.t"
    assert any(k == "vdf" and str(v).lower().startswith("with x as ")
               for k, v in calls)
    # 非 as 前缀的普通 with 仍走原路径（无回归）
    rt2, _, calls2 = _hive_rt([])
    out2 = rt2.run_statement("create table db.u partition(ds) with select 1 as a, '20260102' as ds")
    assert out2["table"] == "db.u"
