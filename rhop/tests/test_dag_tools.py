# -*- coding: utf-8 -*-
"""dag_tools 测试：tasks_dag 纯工具层（真源 Clip tasks_dag.py 1:1）。

图函数依赖 networkx（optional extra vools[dag]），已安装则全量验证，
未安装则 skip（安装提示路径单独用 fake sys.modules 验证）。
数据源用 fake Ready（提供 q/tpl/runs/tasks/workflow 协议），无真 PG。
"""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, r'E:\IDEProjects\AI\vools')
sys.path.insert(0, r'E:\IDEProjects\AI\vools\rhop')

from vools.rhop.task import dag_tools as dt  # noqa: E402
from vools.rhop.task import ready_rules as rr  # noqa: E402

nx = None
try:
    import networkx as nx  # noqa: F401
except ImportError:
    pass

needs_nx = pytest.mark.skipif(nx is None, reason="networkx 未安装（vools[dag] extra）")


class FakeReady(object):
    """Ready 协议桩：预置查询结果按 SQL 片段匹配。"""

    def __init__(self, results, tpl="wf_tpl", runs="wf_run", tasks="wf_tasks",
                 workflow="wf"):
        self.results = results        # list[(关键词, rows)]
        self.tpl = tpl
        self.runs = runs
        self.tasks = tasks
        self.workflow = workflow

    def q(self, sql, args=None, fetch=False):
        for kw, rows in self.results:
            if kw in sql:
                return rows
        return []


# ---------------------------------------------------------------- 纯规则
def test_state_mark_and_mark():
    assert dt.mark({"state": ""}) == "-"
    assert dt.mark({"state": "COMPLETED"}) == "C"
    assert dt.mark({"state": "COMPLETED", "block_type": "skipped"}) == "S"
    assert dt.mark({"state": "RUNNING"}) == "R"
    assert dt.mark({"state": "RETRY_PENDING"}) == "Y"
    assert dt.mark({"state": "WEIRD"}) == "?"


def test_edge_label_basic():
    assert dt.edge_label("", "t1") == ""            # 空输出 -> 无命中
    assert dt.edge_label("a.t1", "t1") == "t1"      # 去库前缀命中
    assert dt.edge_label("T1, t2", "t1 ,t2") == "t1,t2"  # split_list 归一化
    assert dt.edge_label("t1,t1", "t1") == "t1"     # 命中去重


def test_edge_label_truncates_to_60():
    outs = ",".join("t%d" % i for i in range(30))
    assert len(dt.edge_label(outs, outs)) <= 60


def test_edge_label_empty_inputs():
    assert dt.edge_label(None, None) == ""
    assert dt.edge_label("", "") == ""


def test_split_list_reused_from_ready_rules():
    assert rr.split_list("A, B") == ["a", "b"]


# ---------------------------------------------------------------- 缺依赖提示
def test_missing_networkx_hint(monkeypatch):
    builtins_import = __builtins__.__import__ if hasattr(__builtins__, "__import__") \
        else __builtins__["__import__"]

    def fake_import(name, *a, **kw):
        if name == "networkx":
            raise ImportError("No module named networkx")
        return builtins_import(name, *a, **kw)

    monkeypatch.setitem(sys.modules, "networkx", None)
    import builtins
    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(RuntimeError) as exc:
        dt._nx()
    assert "vools[dag]" in str(exc.value)


def test_run_entry_not_migrated():
    assert not hasattr(dt, "run")    # 编排入口不搬
    assert not hasattr(dt, "main")


# ---------------------------------------------------------------- resolve_run_id
def test_resolve_run_id_single():
    r = FakeReady([("run_id is not null", [("r1",)])])
    assert dt.resolve_run_id(r) == "r1"


def test_resolve_run_id_multiple_raises():
    r = FakeReady([("run_id is not null", [("r1",), ("r2",)])])
    with pytest.raises(RuntimeError, match="多个批次"):
        dt.resolve_run_id(r)


def test_resolve_run_id_fallback_to_runs():
    r = FakeReady([("run_id is not null", []),
                   ("created_at desc", [("r9",)])])
    assert dt.resolve_run_id(r) == "r9"


def test_resolve_run_id_all_empty_raises():
    r = FakeReady([("run_id is not null", []), ("created_at desc", [])])
    with pytest.raises(RuntimeError, match="runner 表为空"):
        dt.resolve_run_id(r)


# ---------------------------------------------------------------- 图函数
@needs_nx
def test_build_graph_tpl_mode():
    rows = [
        # key, node_no, prio, out, inp, depends_on, deps_by, policy
        ("a", 0, 100, "t1", "", [], 1, 0),
        ("b", 1, 100, "t2", "t1", ["a"], 1, 31),
    ]
    r = FakeReady([("from wf_tpl", rows)])
    G, meta = dt.build_graph(r, source="tpl")
    assert meta["workflow"] == "wf" and meta["source"] == "tpl"
    assert set(G.nodes()) == {"a", "b"}
    # deps_by=1 输入表 t1 -> 依赖 a；depends_on=[a] 再补一条（同边去重）
    assert list(G.edges()) == [("a", "b")]
    assert G.edges["a", "b"]["label"] == "t1"


@needs_nx
def test_build_graph_runner_mode():
    rows = [
        # task_id, key, state, node_no, prio, deps, out, inp, block_type, reason, err
        (1, "a", "FAILED", 0, 0, [], "t1", "", "error", "boom", "boom"),
        (2, "b", "PENDING", 1, 0, [1], "", "t1", "", "", ""),
    ]
    r = FakeReady([("run_id is not null", [("20261125_01",)]),
                   ("select run_date", [("20261125",)]),
                   ("where run_id=%s", rows)])
    G, meta = dt.build_graph(r)
    assert meta["run_id"] == "20261125_01"
    assert meta["run_date"] == "20261125"
    assert G.nodes["a"]["state"] == "FAILED"
    assert G.edges["a", "b"]["label"] == "t1"   # 依 a 的输出表 t1 触发


@needs_nx
def test_build_graph_runner_empty_raises():
    r = FakeReady([("where run_id=%s", []), ("run_id is not null", [("r1",)])])
    with pytest.raises(RuntimeError, match="没有批次"):
        dt.build_graph(r)


@needs_nx
def test_layer_map_longest_path():
    G = nx.DiGraph()
    G.add_edge("a", "b")
    G.add_edge("b", "c")
    G.add_edge("a", "c")
    lvl = dt.layer_map(G)
    assert lvl == {"a": 0, "b": 1, "c": 2}


@needs_nx
def test_why_text_no_node():
    G = nx.DiGraph()
    assert dt.why_text(G, "ghost") == "why ghost: 图上没有这个任务"


@needs_nx
def test_why_text_completed():
    G = nx.DiGraph()
    G.add_node("a", state="COMPLETED")
    assert dt.why_text(G, "a") == "why a: 已完成"


@needs_nx
def test_why_text_blocked_chain():
    G = nx.DiGraph()
    G.add_node("root", state="FAILED", block_type="error", block_reason="表不存在")
    G.add_node("mid", state="PENDING")
    G.add_node("leaf", state="BLOCKED")
    G.add_edge("root", "mid")
    G.add_edge("mid", "leaf")
    text = dt.why_text(G, "leaf")
    assert "阻塞链" in text and "root[F]" in text
    assert "首个问题" in text and "表不存在" in text


@needs_nx
def test_why_text_lists_pending_upstream():
    G = nx.DiGraph()
    G.add_node("u1", state="RUNNING")
    G.add_node("u2", state="PENDING")
    G.add_node("x", state="PENDING")
    G.add_edge("u1", "x")
    G.add_edge("u2", "x")
    text = dt.why_text(G, "x")
    assert "未完成上游(2)" in text


@needs_nx
def test_render_ascii():
    G = nx.DiGraph()
    G.add_node("a", state="COMPLETED", block_type="")
    G.add_node("b", state="PENDING")
    G.add_edge("a", "b", label="t1")
    meta = {"workflow": "wf", "run_id": "r1", "run_date": "20261125"}
    text = dt.render_ascii(G, meta, why="why b: ...")
    assert "wf" in text and "2节点/1边" in text
    assert "最长链" in text and "a -> b" in text
    assert text.endswith("why b: ...")


@needs_nx
def test_render_ascii_cycle():
    G = nx.DiGraph()
    G.add_edge("a", "b")
    G.add_edge("b", "a")
    text = dt.render_ascii(G, {"workflow": "wf", "run_id": "", "run_date": ""})
    assert "依赖成环" in text


@needs_nx
def test_render_mermaid_and_dot():
    G = nx.DiGraph()
    G.add_node("a", state="FAILED")
    G.add_node("b", state="PENDING")
    G.add_edge("a", "b", label="t|1")   # mermaid 里 | 要转义
    meta = {"workflow": "wf", "run_id": "r1", "run_date": ""}
    mm = dt.render_mermaid(G, meta)
    assert mm.startswith("```mermaid") and 'a["a [F]"]' in mm and "t/1" in mm
    dot = dt.render_dot(G, meta)
    assert dot.startswith("digraph wf {") and '"a" -> "b" [label="t|1"]' in dot


@needs_nx
def test_render_json():
    G = nx.DiGraph()
    G.add_node("a", state="COMPLETED")
    G.add_node("b", state="PENDING")
    G.add_edge("a", "b", label="t1")
    meta = {"workflow": "wf", "run_id": "r1", "run_date": "20261125"}
    d = json.loads(dt.render_json(G, meta, why="w"))
    assert d["why"] == "w" and d["critical_path"] == ["a", "b"]
    assert d["layers"] == {"0": ["a"], "1": ["b"]}
    assert d["edges"][0]["label"] == "t1"
    assert d["nodes"][0]["mark"] == "C"


# ---------------------------------------------------------------- write_share
def test_write_share_preferred_dir(tmp_path):
    p = dt.write_share("hello", "dag_wf_r1", "txt", share_dir=str(tmp_path))
    assert p == os.path.join(str(tmp_path), "dag_wf_r1.txt")
    with open(p, encoding="utf-8") as f:
        assert f.read() == "hello"


def test_write_share_falls_back_to_tempdir(tmp_path, monkeypatch):
    monkeypatch.setattr(dt, "SHARE_DIR", str(tmp_path / "not-exist"))
    p = dt.write_share("data", "n1", "txt", share_dir=None)
    assert os.path.isfile(p) and p.endswith("n1.txt")
    with open(p, encoding="utf-8") as f:
        assert f.read() == "data"


def test_write_share_total_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(dt, "SHARE_DIR", str(tmp_path / "nope"))
    monkeypatch.setattr(dt.tempfile, "gettempdir",
                        lambda: str(tmp_path / "also-nope"))
    with pytest.raises(RuntimeError, match="写产物失败"):
        dt.write_share("x", "n2", "txt", share_dir=str(tmp_path / "third-nope"))
