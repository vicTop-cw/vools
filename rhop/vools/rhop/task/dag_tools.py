# -*- coding: utf-8 -*-
"""vools.rhop.task.dag_tools - 工作流依赖图谱工具（真源 Clip tasks_dag.py 搬迁）

纯工具、只读：不改任何任务状态。两种数据源
  runner（默认）：runner 任务表的 deps + state，排查「为什么这个任务不跑」
  tpl           ：原版任务表的 output_tables/input_tables + depends_on，看设计图

四种输出：ascii（终端）/ mermaid / dot（Graphviz）/ json。
``run`` / ``__main__`` 入口不搬（编排 + mail 属运行面，工作流侧薄壳自拼）。

数据源协议：``r`` 为 :class:`vools.rhop.task.ready_rules.Ready` 实例
（用到 ``r.q`` / ``r.tpl`` / ``r.runs`` / ``r.tasks`` / ``r.workflow``），
表名/开关全部由调用方传。

networkx 为**可选依赖**：全部函数内惰性导入（禁顶层 import），
缺失时统一报带安装提示的 RuntimeError（``pip install 'vools[dag]'``，
py3.6 对应 networkx 2.5.x）。纯规则函数（mark / edge_label / write_share）零依赖。

py3.6 兼容：禁 f-string / walrus / dataclasses。
"""
from __future__ import absolute_import

import json
import os
import tempfile

from .ready_rules import split_list

__all__ = ["SHARE_DIR", "STATE_MARK", "mark", "edge_label", "resolve_run_id",
           "build_graph", "layer_map", "why_text", "render_ascii",
           "render_mermaid", "render_dot", "render_json", "write_share"]

#: 环境默认值（不是业务配置，业务配置写在调用方薄壳；Windows 侧请显式传 share_dir）
SHARE_DIR = "/mnt/bdap/nabops_victorchen/Share"

STATE_MARK = {"COMPLETED": "C", "RUNNING": "R", "LOCKED": "L", "PENDING": "P",
              "FAILED": "F", "BLOCKED": "B", "RETRY_PENDING": "Y"}


def _nx():
    """函数内惰性导入 networkx；缺失给明确安装提示（vools[dag] extra）。"""
    try:
        import networkx as nx
        return nx
    except ImportError:
        raise RuntimeError(
            "vools.rhop.task.dag_tools 需要 networkx："
            "pip install 'vools[dag]'（py3.6 对应 networkx 2.5.x）")


def mark(node):
    """节点状态单字符标记（COMPLETED+skipped 记 S，空态 '-'，未知 '?'）。"""
    st = node.get("state") or ""
    if not st:
        return "-"
    if st == "COMPLETED" and node.get("block_type") == "skipped":
        return "S"
    return STATE_MARK.get(st, "?")


def edge_label(dep_outputs, node_inputs):
    """依赖边的触发表（只保留裸表名，去掉库前缀，便于排版）。"""
    outs = {}
    for t in split_list(dep_outputs):
        outs[t.split(".")[-1]] = 1
    hit = []
    for t in split_list(node_inputs):
        s = t.split(".")[-1]
        if s in outs and s not in hit:
            hit.append(s)
    return ",".join(hit)[:60]


def resolve_run_id(r):
    """runner 表里唯一批次直接用；多批次要求显式指定；全空看 runs 表。"""
    rows = r.q("select distinct run_id from " + r.tasks
               + " where run_id is not null limit 5", fetch=True)
    if len(rows) > 1:
        raise RuntimeError("runner 表里有多个批次，请指定 RUN_ID: %s"
                           % ",".join(str(x[0]) for x in rows))
    if rows:
        return rows[0][0]
    rows = r.q("select run_id from " + r.runs
               + " order by created_at desc limit 1", fetch=True)
    if rows:
        return rows[0][0]
    raise RuntimeError("runner 表为空，runs 表也没有批次")


def build_graph(r, source="runner", run_id=""):
    """返回 (DiGraph, meta)。节点属性：state/block_type/block_reason/last_error/output_tables…"""
    nx = _nx()
    G = nx.DiGraph()
    meta = {"workflow": r.workflow, "source": source, "run_id": "", "run_date": ""}

    if source == "tpl":
        rows = r.q(
            "select task_key, coalesce(node_no,0), coalesce(priority,100), "
            "coalesce(output_tables,''), coalesce(input_tables,''), "
            "coalesce(depends_on,'{}'), coalesce(deps_by,1), coalesce(run_policy,0) "
            "from " + r.tpl + " where enabled order by task_key", fetch=True)
        outs = {}
        for key, node_no, prio, out, inp, dep_on, deps_by, pol in rows:
            G.add_node(key, state="", node_no=node_no, priority=prio,
                       output_tables=out, input_tables=inp, run_policy=pol,
                       deps_by=deps_by, block_type="", block_reason="", last_error="")
            for t in split_list(out):
                outs.setdefault(t, []).append(key)
        for key, node_no, prio, out, inp, dep_on, deps_by, pol in rows:
            for p in (dep_on or []):
                if p in G and p != key:
                    G.add_edge(p, key, label="")
            if deps_by == 1:
                for t in split_list(inp):
                    for p in outs.get(t, []):
                        if p != key:
                            G.add_edge(p, key, label=t.split(".")[-1])
        return G, meta

    if not run_id:
        run_id = resolve_run_id(r)
    rows = r.q(
        "select task_id, task_key, coalesce(state,''), coalesce(node_no,0), "
        "coalesce(priority,0), coalesce(deps,'{}'), coalesce(output_tables,''), "
        "coalesce(input_tables,''), coalesce(block_type,''), coalesce(block_reason,''), "
        "coalesce(left(last_error,300),'') "
        "from " + r.tasks + " where run_id=%s order by task_key", (run_id,), True)
    if not rows:
        raise RuntimeError("runner 表里没有批次 %s 的任务" % run_id)
    id2key = {}
    for tid, key, st, node_no, prio, deps, out, inp, bt, br, err in rows:
        id2key[tid] = key
        G.add_node(key, task_id=tid, state=st, node_no=node_no, priority=prio,
                   output_tables=out, input_tables=inp, block_type=bt,
                   block_reason=br, last_error=err)
    for tid, key, st, node_no, prio, deps, out, inp, bt, br, err in rows:
        for d in (deps or []):
            p = id2key.get(d)
            if p and p != key:
                G.add_edge(p, key, label=edge_label(G.nodes[p].get("output_tables", ""), inp))
    meta["run_id"] = run_id
    rd = r.q("select run_date from " + r.runs + " where run_id=%s", (run_id,), True)
    if rd:
        meta["run_date"] = str(rd[0][0])
    return G, meta


def layer_map(G):
    """最长路径分层：L0 为无上游，L(n)=max(L(pred))+1。"""
    nx = _nx()
    lvl = {}
    for n in nx.topological_sort(G):
        preds = list(G.predecessors(n))
        lvl[n] = 0 if not preds else max(lvl[p] for p in preds) + 1
    return lvl


def why_text(G, key):
    """为什么这个任务没跑：找最近失败/阻塞祖先，否则列未完成上游。"""
    nx = _nx()
    if key not in G:
        return "why %s: 图上没有这个任务" % key
    st = G.nodes[key].get("state") or ""
    if st == "COMPLETED":
        return "why %s: 已完成" % key
    lines = ["why %s: 当前 %s" % (key, st or "?")]
    acyclic = nx.is_directed_acyclic_graph(G)
    anc = nx.ancestors(G, key) if acyclic else set()
    bad = [a for a in anc if G.nodes[a].get("state") in ("FAILED", "BLOCKED")]
    if bad:
        best, path = None, None
        for b in bad:
            try:
                p = nx.shortest_path(G, b, key)
            except Exception:
                continue
            if path is None or len(p) < len(path):
                best, path = b, p
        if path:
            lines.append("  阻塞链: " + " <- ".join("%s[%s]" % (x, mark(G.nodes[x]))
                                                   for x in reversed(path)))
            nd = G.nodes[best]
            lines.append("  首个问题: %s %s %s" % (best, nd.get("block_type", ""),
                                                  (nd.get("block_reason") or nd.get("last_error") or "")[:160]))
            return "\n".join(lines)
    pend = []
    preds = list(G.predecessors(key))
    for p in preds:
        if G.nodes[p].get("state") != "COMPLETED":
            pend.append("%s[%s]" % (p, mark(G.nodes[p])))
    if pend:
        lines.append("  未完成上游(" + str(len(pend)) + "): " + ", ".join(sorted(pend)))
    elif st == "BLOCKED":
        lines.append("  上游都完成了，看自身 block_reason: "
                     + (G.nodes[key].get("block_reason") or "")[:160])
    return "\n".join(lines)


def render_ascii(G, meta, why=""):
    nx = _nx()
    n, e = G.number_of_nodes(), G.number_of_edges()
    out = ["%s  %s  data=%s  %d节点/%d边"
           % (meta["workflow"], meta["run_id"] or "(tpl)", meta["run_date"] or "-", n, e)]
    acyclic = nx.is_directed_acyclic_graph(G)
    if not acyclic:
        try:
            cyc = next(nx.simple_cycles(G))
            out.append("!! 依赖成环: " + " -> ".join(list(cyc) + [cyc[0]]))
        except Exception:
            out.append("!! 依赖成环")
        lvl = dict((k, i) for i, k in enumerate(G.nodes()))
    else:
        lvl = layer_map(G)
        out.append("层级: %d" % ((max(lvl.values()) + 1) if lvl else 0))
    buckets = {}
    for k, v in lvl.items():
        buckets.setdefault(v, []).append(k)
    for i in sorted(buckets):
        parts = []
        for k in sorted(buckets[i]):
            parts.append("%s[%s]" % (k, mark(G.nodes[k])))
        out.append("  L%-2d %s" % (i, "  ".join(parts)))
    out.append("")
    out.append("依赖边:")
    for s in sorted(G.nodes()):
        tg = sorted(G.successors(s))
        if not tg:
            continue
        items = []
        for t in tg:
            lab = G.edges[s, t].get("label") or ""
            items.append(t + (" [" + lab + "]" if lab else ""))
        out.append("  %-16s -> %s" % (s, ", ".join(items)))
    if acyclic:
        try:
            cp = nx.dag_longest_path(G)
            if len(cp) > 1:
                out.append("")
                out.append("最长链: " + " -> ".join(cp))
        except Exception:
            pass
    if why:
        out.append("")
        out.append(why)
    return "\n".join(out)


def render_mermaid(G, meta):
    out = ["```mermaid", "graph TD"]
    for k in G.nodes():
        out.append('  %s["%s [%s]"]' % (k, k, mark(G.nodes[k])))
    for s, t in G.edges():
        lab = G.edges[s, t].get("label") or ""
        if lab:
            out.append("  %s -->|%s| %s" % (s, lab.replace("|", "/"), t))
        else:
            out.append("  %s --> %s" % (s, t))
    out.append("```")
    return "\n".join(out)


def render_dot(G, meta):
    out = ["digraph %s {" % meta["workflow"], "  rankdir=LR;",
           "  node [shape=box, fontsize=10];"]
    for k in G.nodes():
        out.append('  "%s" [label="%s [%s]"];' % (k, k, mark(G.nodes[k])))
    for s, t in G.edges():
        lab = G.edges[s, t].get("label") or ""
        out.append('  "%s" -> "%s"%s;'
                   % (s, t, (' [label="%s"]' % lab.replace('"', "'")) if lab else ""))
    out.append("}")
    return "\n".join(out)


def render_json(G, meta, why=""):
    nx = _nx()
    d = {"meta": meta,
         "nodes": [],
         "edges": [],
         "layers": {},
         "critical_path": [],
         "why": why}
    lvl = layer_map(G) if nx.is_directed_acyclic_graph(G) else {}
    for k in G.nodes():
        nd = dict(G.nodes[k])
        nd["key"] = k
        nd["mark"] = mark(G.nodes[k])
        d["nodes"].append(nd)
    for s, t in G.edges():
        d["edges"].append({"from": s, "to": t, "label": G.edges[s, t].get("label") or ""})
    if lvl:
        for k, v in lvl.items():
            d["layers"].setdefault(str(v), []).append(k)
        d["critical_path"] = nx.dag_longest_path(G)
    return json.dumps(d, ensure_ascii=False, default=str, indent=2)


def write_share(text, filename, ext, share_dir=None):
    """产物落盘：先试 share_dir（默认 SHARE_DIR），失败退系统临时目录。"""
    for d in (share_dir or SHARE_DIR, tempfile.gettempdir()):
        try:
            if not os.path.isdir(d):
                continue
            p = os.path.join(d, filename + "." + ext)
            f = open(p, "w", encoding="utf-8", newline="\n")
            f.write(text)
            f.close()
            return p
        except Exception:
            continue
    raise RuntimeError("写产物失败: " + filename)
