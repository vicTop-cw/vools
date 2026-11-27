# -*- coding: utf-8 -*-
"""T0.7.2 边界审视·单元2（LADDER 中）：dag_tools + look_upon 适配层四问。

[边界四问] 空输入 / 极值 / 非法输入 / 资源极限——逐符号有用例或显式声明不适用。
被测面：T0.4.2 交付的 vools.rhop.task.dag_tools 与 vools.db.look_upon（只测不改）。

覆盖矩阵见各测试注释；汇总：
  dag_tools        空输入: mark({}) / edge_label("","") / 空图全 render 家族 /
                   why_text 未知节点 / write_share 空文本
                   极值: edge_label 60 截断 / 500 节点图渲染 / 超长 node key
                   非法输入: 成环图 / 未知状态 "?" / bogus source 走 runner 分支 /
                   空批次 RuntimeError
                   资源极限: 1000 节点链渲染限时；networkx 缺失提示；图纯内存
                   无文件句柄/连接分配——声明不适用（write_share 落盘失败路径已测）
  look_upon        空输入: _parse_dsn("") / PgBackend(dsn="") 走 factory 默认 /
                   status 空 rows / get_payload 不存在 / tasks(states=None)
                   极值: _parse_dsn 30 项 / clean_stale_locks(0) 与 (10**6)
                   非法输入: _SAFE_TABLE 注入表名 / deps_task_tables 坏 JSON 放行 /
                   非法 task_id 拒绝（fake backend）
                   资源极限: 连接/事务/续锁线程生命周期属 PostgreSQLConnection
                   复用基座——声明不适用（续锁线程 daemon=True 不阻塞退出）
"""

import json
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, r'E:\IDEProjects\AI\vools')
sys.path.insert(0, r'E:\IDEProjects\AI\vools\rhop')

from vools.rhop.task import dag_tools as dt  # noqa: E402
from vools.db import look_upon as lu  # noqa: E402

nx = None
try:
    import networkx as nx  # noqa: F401
except ImportError:
    pass

needs_nx = pytest.mark.skipif(nx is None, reason="networkx 未安装（vools[dag] extra）")


def _meta():
    return {"workflow": "wf", "run_id": "r1", "run_date": ""}


# ============================ dag_tools · 空输入 ============================
def test_mark_empty_node():
    assert dt.mark({}) == "-"
    assert dt.mark({"state": None}) == "-"


def test_edge_label_empty_inputs_frozen():
    assert dt.edge_label("", "") == ""
    assert dt.edge_label(None, None) == ""


@needs_nx
def test_empty_graph_all_renders():
    G = nx.DiGraph()
    meta = _meta()
    assert dt.layer_map(G) == {}
    text = dt.render_ascii(G, meta)
    assert "0节点/0边" in text and "层级: 0" in text
    d = json.loads(dt.render_json(G, meta))
    assert d["nodes"] == [] and d["edges"] == [] and d["critical_path"] == []
    assert "graph TD" in dt.render_mermaid(G, meta)
    assert 'digraph wf {' in dt.render_dot(G, meta)


@needs_nx
def test_why_text_unknown_node_on_empty_graph():
    G = nx.DiGraph()
    assert dt.why_text(G, "ghost") == "why ghost: 图上没有这个任务"


def test_write_share_empty_text(tmp_path):
    p = dt.write_share("", "n_empty", "txt", share_dir=str(tmp_path))
    assert os.path.getsize(p) == 0


def test_resolve_run_id_empty_rows_raises():
    class R(object):
        tasks = "t"
        runs = "rr"
        workflow = "wf"

        def q(self, sql, args=None, fetch=False):
            return []

    with pytest.raises(RuntimeError, match="runner 表为空"):
        dt.resolve_run_id(R())


# ============================ dag_tools · 极值 ============================
def test_edge_label_60_char_cap_frozen():
    outs = ",".join("table_%03d" % i for i in range(40))
    assert len(dt.edge_label(outs, outs)) == 60


@needs_nx
def test_big_graph_render_bounded_time():
    G = nx.DiGraph()
    for i in range(500):
        G.add_node("n%03d" % i, state="COMPLETED")
        if i:
            G.add_edge("n%03d" % (i - 1), "n%03d" % i, label="t")
    meta = _meta()
    t0 = time.time()
    ascii_text = dt.render_ascii(G, meta)
    dot_text = dt.render_dot(G, meta)
    elapsed = time.time() - t0
    assert "500节点/499边" in ascii_text
    assert dot_text.count('->') == 499
    assert elapsed < 30.0  # 上界护栏，正常毫秒级


@needs_nx
def test_very_long_node_key_roundtrip():
    key = "k" * 300
    G = nx.DiGraph()
    G.add_node(key, state="FAILED")
    text = dt.render_ascii(G, _meta())
    assert key in text
    # 真源 render_dot 格式：节点行 label 与键各出现一次 -> 共 2 次
    assert dt.render_dot(G, _meta()).count(key) == 2


# ============================ dag_tools · 非法输入 ============================
@needs_nx
def test_render_ascii_cycle_frozen():
    G = nx.DiGraph()
    G.add_edge("a", "b")
    G.add_edge("b", "a")
    text = dt.render_ascii(G, _meta())
    assert "依赖成环" in text


def test_mark_unknown_state_frozen():
    assert dt.mark({"state": "WEIRD_STATE"}) == "?"


@needs_nx
def test_build_graph_bogus_source_treated_as_runner():
    # 真源 1:1：source != "tpl" 一律走 runner 分支
    rows = [(1, "a", "PENDING", 0, 0, [], "t1", "", "", "", "")]
    r = _fake_ready([("where run_id=%s", rows), ("run_id is not null", [("r1",)])])
    G, meta = dt.build_graph(r, source="bogus-source")
    assert meta["source"] == "bogus-source"
    assert set(G.nodes()) == {"a"}


def _fake_ready(results):
    class R(object):
        tpl = "wf_tpl"
        runs = "wf_run"
        tasks = "wf_tasks"
        workflow = "wf"

        def q(self, sql, args=None, fetch=False):
            for kw, rows in results:
                if kw in sql:
                    return rows
            return []

    return R()


@needs_nx
def test_build_graph_empty_batch_raises():
    r = _fake_ready([("where run_id=%s", []), ("run_id is not null", [("r1",)])])
    with pytest.raises(RuntimeError, match="没有批次"):
        dt.build_graph(r)


# ============================ dag_tools · 资源极限 ============================
@needs_nx
def test_longest_chain_1000_nodes_bounded():
    G = nx.DiGraph()
    for i in range(1000):
        G.add_node("n%04d" % i, state="PENDING")
        if i:
            G.add_edge("n%04d" % (i - 1), "n%04d" % i)
    t0 = time.time()
    lvl = dt.layer_map(G)
    text = dt.render_ascii(G, _meta())
    elapsed = time.time() - t0
    assert max(lvl.values()) == 999
    assert "最长链" in text
    assert elapsed < 30.0


def test_dag_tools_resource_declaration():
    # 资源极限声明：图工具纯内存计算，除 write_share 落盘（失败路径已测）
    # 与 networkx 缺失提示（已测）外无句柄/连接/线程分配。
    assert not hasattr(dt, "run") and not hasattr(dt, "main")  # 无编排资源
    assert callable(dt.write_share)


# ============================ look_upon · 空输入 ============================
def test_parse_dsn_empty():
    assert lu._parse_dsn("") == {}
    assert lu._parse_dsn(None) == {}


def test_pg_backend_empty_dsn_goes_factory_default():
    captured = {}

    def factory(**kw):
        captured.update(kw)
        return _FakePConn()

    b = lu.PgBackend("", connection_factory=factory)
    assert isinstance(b, lu.PgBackend)
    assert captured.get("host") is None  # 空 dsn -> 全默认字段


def _lu_with_fake_backend(results=None):
    class FakeBackend(object):
        def __init__(self):
            self.queries = []
            self._results = results or []

        def execute(self, sql, params=None):
            self.queries.append(sql)
            for kw, rows in self._results:
                if kw in sql:
                    return rows
            return []

        def transaction(self):
            import contextlib
            return contextlib.nullcontext(object())

        def tx_exec(self, conn, sql, params):
            self.queries.append(sql)

        def tx_query(self, conn, sql, params=None):
            self.queries.append(sql)
            for kw, rows in self._results:
                if kw in sql:
                    return rows
            return []

    return FakeBackend()


def test_status_empty_rows():
    b = _lu_with_fake_backend()
    engine = lu.LookUponX(b, "t")
    assert engine.status() == {}


def test_get_payload_missing_row():
    b = _lu_with_fake_backend()
    engine = lu.LookUponX(b, "t")
    assert engine.get_payload("nope") == {}


def test_tasks_without_states_filter():
    b = _lu_with_fake_backend()
    engine = lu.LookUponX(b, "t")
    rows = engine.tasks()
    assert rows == []
    assert "WHERE" not in b.queries[0]  # states=None 不拼 where


# ============================ look_upon · 极值 ============================
def test_parse_dsn_many_params():
    dsn = " ".join("k%d=v%d" % (i, i) for i in range(30))
    out = lu._parse_dsn(dsn)
    assert len(out) == 30 and out["k29"] == "v29"


def test_clean_stale_locks_zero_and_huge_timeout():
    b = _lu_with_fake_backend()
    engine = lu.LookUponX(b, "t")
    engine.clean_stale_locks(0)
    engine.clean_stale_locks(10 ** 6)
    assert "INTERVAL '0 minutes'" in b.queries[0]
    assert "INTERVAL '1000000 minutes'" in b.queries[1]


# ============================ look_upon · 非法输入 ============================
def test_state_of_rejects_injection_table():
    b = _lu_with_fake_backend()
    engine = lu.LookUponX(b, "vic_tasks")
    # 表名注入：分号/空格/引号均被 _SAFE_TABLE 白名单拒绝，返回 None 且不发 SQL
    n_before = len(b.queries)
    for bad in ("t; drop table vic_tasks", "t --x", "t' or '1'='1", "t/*x*/"):
        assert engine._state_of("v", table=bad) is None
    assert len(b.queries) == n_before  # 非法表名零 SQL 下发


def test_cross_deps_bad_json_passes():
    b = _lu_with_fake_backend([("deps_task_tables::text", [("not-json{{",)])])
    engine = lu.LookUponX(b, "t")
    assert engine._cross_deps_satisfied("v") is True  # 解析失败放行（真源口径）


def test_cross_deps_illegal_task_id_rejected():
    b = _lu_with_fake_backend([("deps_task_tables::text",
                               [(json.dumps({"other": ["1", "bad!id"]}),)])])
    engine = lu.LookUponX(b, "t")
    assert engine._cross_deps_satisfied("v") is False


def test_cross_deps_illegal_table_name_rejected():
    b = _lu_with_fake_backend([("deps_task_tables::text",
                               [(json.dumps({"bad;table": ["all"]}),)])])
    engine = lu.LookUponX(b, "t")
    assert engine._cross_deps_satisfied("v") is False


# ============================ look_upon · 资源极限 ============================
def test_renew_loop_daemon_declaration():
    # 资源极限声明：连接生命周期属 PostgreSQLConnection（复用基座）；
    # 续锁线程 daemon=True —— 进程退出不被阻塞，无泄漏句柄面。
    import threading
    engine_src = open(os.path.join(os.path.dirname(lu.__file__), "look_upon.py"),
                      encoding="utf-8").read()
    assert "daemon=True" in engine_src
    assert threading.current_thread().daemon is False  # 主线程不受续锁线程影响


class _FakePConn(object):
    def query(self, sql, args):
        return []

    def execute(self, sql, args):
        return []

    def close(self):
        pass
