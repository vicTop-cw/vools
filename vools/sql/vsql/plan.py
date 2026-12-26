# -*- coding: utf-8 -*-
"""vools.sql.vsql.plan — IR(plan.json) 序列化 / 重装载。

2026-12-03（裁决 B / SYNTAX §7）：**产出侧**完全重写为工程级扁平契约——
顶层 `version/template/vars[]/loops[]/checks[]/statements[]/saves[]/segments[]`；
不再产出 `src/base_dir/source/nodes[]`。`version` 恒 1（换轨非升版）。

**读取侧**双轨：新扁平结构按真源解析；旧 v1（`src/nodes`）仍可装载，
未知键忽略。SYNTAX §7 只追加字段，故 `template_path/template_root/order/parent`
等为圆往返所需的追加键，不改变真源字段语义。

圆往返判据（T0.5.1 R3）：`compile_text → job_to_plan → plan_to_job` 的
`emit_sql` 逐字一致；mbt golden 逐字段对拍按可达性 ratchet 放 T0.6.1。
"""
import json
import os
import re

from .errors import VsqlError
from .parser import Job, Segment, LoopNode, VarDef
from .runtime import deps_of, split_statements

__all__ = [
    "SCHEMA_VERSION", "PlanError",
    "job_to_plan", "plan_to_job", "dump_plan", "load_plan",
]

SCHEMA_VERSION = 1


class PlanError(VsqlError):
    """plan.json schema 校验失败。"""


def _loop_mode(node, var_defs):
    """变量值编译期可解（`str` 字面量）且按 sep 拆分 ≤100 → static。"""
    vd = None
    for v in var_defs:
        if v.name == node.var:
            vd = v
            break
    if vd is None or vd.kind != "str":
        return "dynamic"
    sep = node.sep or ","
    vals = [x for x in vd.value.split(sep) if x.strip() != ""]
    return "static" if len(vals) <= 100 else "dynamic"


def _annotate_loop_modes(nodes, var_defs):
    for n in nodes:
        if isinstance(n, LoopNode):
            n.mode = _loop_mode(n, var_defs)
            _annotate_loop_modes(n.body, var_defs)


def _walk_flat(nodes, loops, out=None):
    """按文档序产出 `(segment, loop_path, idx_in_loop, order)`（含循环体）。"""
    if out is None:
        out = []
    for n in nodes:
        if isinstance(n, Segment):
            lp = tuple(loops)
            idx = sum(1 for s, l, _i, _o in out if l == lp) + 1
            out.append((n, lp, idx, len(out)))
        elif isinstance(n, LoopNode):
            _walk_flat(n.body, loops + [n.name], out)
    return out


def _segment_key(job, seg, loop_path, idx_in_loop, order):
    """SYNTAX §5.3：有 @sql/block 名 → {名}；loop 实例 → {名}__N；
    无名无循环段保留 `<file>#<idx>`（仅旧 plan 读取路径的兼容形态）。"""
    if getattr(seg, "name", None):
        base = seg.name
    elif loop_path:
        base = loop_path[-1]
    else:
        base = "%s#%d" % (job.path, order + 1)
    if loop_path:
        return "%s__%d" % (base, idx_in_loop)
    return base


def _partitions_of(text):
    m = re.search(r"\bpartition\s*\(([^)]*)\)", text or "", re.I)
    return [p.strip() for p in m.group(1).split(",") if p.strip()] if m else []


def _full_table_scan(text):
    clean = re.sub(r"--[^\n]*", "", text or "")
    return bool(re.search(r"\bselect\s+\*\s+from\b", clean, re.I)) \
        and not re.search(r"\bwhere\b", clean, re.I)


def job_to_plan(job):
    """Job -> SYNTAX §7 工程级扁平 plan dict（version 恒 1）。"""
    _annotate_loop_modes(job.nodes, job.var_defs)
    flat = _walk_flat(job.nodes, [])

    loops = []
    def collect_loops(nodes, parent=None):
        for n in nodes:
            if isinstance(n, LoopNode):
                loops.append({
                    "name": n.name, "var": n.var, "sep": n.sep,
                    "line": n.line, "end_line": getattr(n, "end_line", 0) or 0,
                    "mode": getattr(n, "mode", None), "parent": parent,
                    "parallel_work_id": getattr(n, "parallel_work_id", None),
                    "order": len(loops),
                })
                collect_loops(n.body, n.name)
    collect_loops(job.nodes)

    segments, statements, saves, checks = [], [], [], []
    stmt_no = 0
    for seg, loop_path, idx_in_loop, order in flat:
        key = _segment_key(job, seg, loop_path, idx_in_loop, order)
        segments.append({
            "key": key,
            "name": getattr(seg, "name", None),
            "line": getattr(seg, "line", 0),
            "text": seg.text,
            "kind": "block" if getattr(seg, "is_block", False) else "segment",
            "loop": list(loop_path),
            "order": order,
            "check": bool(getattr(seg, "check", False)),
            "check_mode": getattr(seg, "check_mode", None),
            "check_opts": getattr(seg, "check_opts", None) or {},
            "render": getattr(seg, "render_decl", None),
            "after": [dict(d) for d in (getattr(seg, "afters", None) or [])],
            "transforms": list(getattr(seg, "transforms", None) or []),
            "sinks": list(getattr(seg, "sinks", None) or []),
            "dialect": getattr(seg, "dialect", None),
            "includes": list(getattr(seg, "includes", None) or []),
        })
        if getattr(seg, "check", False):
            checks.append({
                "key": key, "name": getattr(seg, "name", None),
                "mode": getattr(seg, "check_mode", None),
                "opts": getattr(seg, "check_opts", None) or {},
                "line": getattr(seg, "line", 0),
            })
        for mode, target in (getattr(seg, "saves", None) or []):
            saves.append({"key": key, "mode": mode, "target": target,
                          "line": getattr(seg, "line", 0)})
        for text in split_statements(seg.text):
            stmt_no += 1
            statements.append({
                "line": getattr(seg, "line", 0) + stmt_no - 1,
                "deps": deps_of(text),
                "partitions": _partitions_of(text),
                "full_table_scan": _full_table_scan(text),
                "text": text,
                "key": key,
            })

    out = {
        "version": SCHEMA_VERSION,
        "template": getattr(job, "source", "") or "",
        "template_path": job.path,
        "template_root": job.base_dir,
        "vars": [
            {
                "name": v.name, "kind": v.kind, "value": v.value,
                "line": v.line, "pg": bool(v.pg), "expr": bool(v.expr),
                "mapping": dict(v.mapping or {}),
                "dialect": getattr(v, "dialect", "") or "",
                "run_form": getattr(v, "run_form", "") or "",
            }
            for v in job.var_defs
        ],
        "loops": loops,
        "checks": checks,
        "statements": statements,
        "saves": saves,
        "segments": segments,
    }
    if getattr(job, "dep_decls", None):
        out["deps"] = [dict(d) for d in job.dep_decls]
    return out


def _var_def_from_rec(v):
    """单个 VarDef 记录 -> VarDef（SYNTAX §7 旧键 pg/run_file 读取兼容）。

    新契约落 `dialect` + `run_form`；旧 plan 可能只有 `pg`（bool）或
    `run_file`（bool）。读取侧按「只追加字段、忽略未知键」双轨归一：
    - `pg=true` 且未给 dialect → dialect="pg"（旧键 pg 兼容）；
    - `run_file=true` 且 kind=file → kind="run_file"、run_form="file"
      （旧键 run_file 兼容）。
    """
    kind = v.get("kind", "str")
    dialect = v.get("dialect", "") or ""
    run_form = v.get("run_form", "") or ""
    pg = bool(v.get("pg", False))
    if v.get("run_file") and kind == "file":
        kind = "run_file"
        if not run_form:
            run_form = "file"
    # pg 旧键只对 run 家族有意义；普通 str/file/expr 不得被误标 pg 方言。
    if pg and not dialect and kind in ("run", "run_file"):
        dialect = "pg"
    return VarDef(
        v["name"], kind, v["value"], v.get("line", 0),
        pg=pg, expr=bool(v.get("expr", False)),
        mapping=dict(v.get("mapping") or {}),
        dialect=dialect, run_form=run_form)


def _var_defs_from_plan(plan):
    return [_var_def_from_rec(v) for v in (plan.get("vars") or [])]


def _flat_job_from_plan(plan):
    """SYNTAX §7 扁平契约 -> Job（圆往返保真）。"""
    var_defs = _var_defs_from_plan(plan)
    loops = []
    for rec in (plan.get("loops") or []):
        n = LoopNode(rec["name"], rec["var"], rec.get("sep", ","),
                     rec.get("line", 0),
                     parallel_work_id=rec.get("parallel_work_id"))
        n.mode = rec.get("mode")
        n.end_line = rec.get("end_line", 0)
        loops.append((rec, n))
    by_name = dict((rec["name"], node) for rec, node in loops)
    var_of = dict((rec["name"], rec["var"]) for rec, _node in loops)
    for rec, node in loops:
        parent = by_name.get(rec.get("parent"))
        if parent is not None:
            parent.body.append(node)
    roots = [node for rec, node in loops if not rec.get("parent")]

    segments = []
    for rec in (plan.get("segments") or []):
        seg = Segment(rec.get("text", ""), rec.get("line", 0))
        seg.name = rec.get("name")
        seg.is_block = rec.get("kind") == "block"
        seg.check = bool(rec.get("check", False))
        seg.check_mode = rec.get("check_mode")
        seg.check_opts = rec.get("check_opts") or {}
        seg.render_decl = rec.get("render")
        seg.afters = [dict(d) for d in (rec.get("after") or [])]
        seg.transforms = list(rec.get("transforms") or [])
        seg.sinks = list(rec.get("sinks") or [])
        seg.dialect = rec.get("dialect")
        seg.includes = list(rec.get("includes") or [])
        lp = list(rec.get("loop") or [])
        seg.loops = [(name, var_of.get(name, "")) for name in lp]
        saves = [x for x in (plan.get("saves") or []) if x.get("key") == rec.get("key")]
        if saves:
            seg.saves = [(x["mode"], x["target"]) for x in saves]
            seg.save = seg.saves[0]
        segments.append((rec, seg))

    for rec, seg in segments:
        lp = list(rec.get("loop") or [])
        if lp:
            parent = by_name.get(lp[-1])
            if parent is not None:
                parent.body.append(seg)
                continue
        roots.append(seg)
    roots.sort(key=lambda n: getattr(n, "line", 0))

    path = plan.get("template_path") or "<text>"
    root = plan.get("template_root") or ""
    job = Job(path, root, var_defs, roots,
              deps=plan.get("deps") or [])
    job.source = plan.get("template", "") or ""
    job.validate()
    return job


def plan_to_job(plan):
    """plan dict -> Job（新扁平契约 + 旧 v1 双轨；校验失败抛 PlanError）。"""
    if not isinstance(plan, dict):
        raise PlanError("plan.json 顶层必须是对象")
    if plan.get("version") != SCHEMA_VERSION:
        raise PlanError("plan.json version 必须为 %d，实际 %r"
                        % (SCHEMA_VERSION, plan.get("version")))
    if "segments" in plan and "template" in plan:
        return _flat_job_from_plan(plan)
    for key in ("src", "vars", "nodes"):
        if key not in plan:
            raise PlanError("plan.json 缺少必填字段：%s" % key)
    var_defs = _var_defs_from_plan(plan)
    nodes = _nodes_from_plan(plan["nodes"])
    job = Job(plan["src"], plan.get("base_dir") or "", var_defs, nodes)
    job.source = plan.get("source", "") or ""
    job.dep_decls = [dict(d) for d in (plan.get("deps") or [])]
    job.validate()
    return job


def dump_plan(job, path, indent=2):
    text = json.dumps(job_to_plan(job), indent=indent, ensure_ascii=False)
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text + "\n")
    return path


def load_plan(path):
    with open(path, "r", encoding="utf-8") as f:
        plan = json.load(f)
    return plan_to_job(plan)


# ---------------- 旧 v1 读取路径（<file>#<idx> 仅留此处，裁决 B）

def _nodes_to_plan(nodes):
    """旧 v1 节点树（保留供旧 golden 读取方/回归锁使用）。"""
    out = []
    for n in nodes:
        if isinstance(n, Segment):
            out.append({
                "kind": "block" if getattr(n, "is_block", False) else "segment",
                "name": n.name, "line": n.line, "text": n.text,
                "check": bool(n.check), "check_mode": n.check_mode,
                "check_opts": n.check_opts or {},
                "render": getattr(n, "render_decl", None),
                "save": list(n.save) if n.save else None,
                "loops": [[ln, lv] for ln, lv in n.loops],
                "transforms": list(getattr(n, "transforms", []) or []),
                "sinks": list(getattr(n, "sinks", []) or []),
                "dialect": getattr(n, "dialect", None),
                "after": [dict(d) for d in (getattr(n, "afters", []) or [])],
            })
        elif isinstance(n, LoopNode):
            out.append({
                "kind": "loop", "name": n.name, "var": n.var, "sep": n.sep,
                "line": n.line,
                "parallel_work_id": getattr(n, "parallel_work_id", None),
                "mode": getattr(n, "mode", None),
                "body": _nodes_to_plan(n.body),
            })
        else:
            raise PlanError("未知 IR 节点类型：%r" % type(n).__name__)
    return out


def _nodes_from_plan(nodes):
    out = []
    for n in nodes:
        if not isinstance(n, dict) or "kind" not in n:
            raise PlanError("IR 节点缺少 kind 字段：%r" % (n,))
        if n["kind"] in ("segment", "block"):
            seg = Segment(n["text"], n.get("line", 0))
            seg.name = n.get("name")
            seg.is_block = n["kind"] == "block"
            seg.check = bool(n.get("check", False))
            seg.check_mode = n.get("check_mode")
            seg.check_opts = n.get("check_opts") or {}
            seg.render_decl = n.get("render")
            save = n.get("save")
            seg.save = (save[0], save[1]) if save else None
            seg.saves = [tuple(x) for x in n["saves"]] if "saves" in n \
                else ([seg.save] if seg.save else [])
            seg.includes = list(n.get("includes") or [])
            seg.loops = [(p[0], p[1]) for p in (n.get("loops") or [])]
            seg.transforms = list(n.get("transforms") or [])
            seg.sinks = list(n.get("sinks") or [])
            seg.dialect = n.get("dialect")
            seg.afters = [dict(d) for d in (n.get("after") or [])]
            out.append(seg)
        elif n["kind"] == "loop":
            node = LoopNode(n["name"], n["var"], n.get("sep", ","),
                            n.get("line", 0),
                            parallel_work_id=n.get("parallel_work_id"))
            node.mode = n.get("mode")
            node.body = _nodes_from_plan(n.get("body") or [])
            out.append(node)
        else:
            raise PlanError("未知 IR 节点 kind：%r" % (n["kind"],))
    return out
