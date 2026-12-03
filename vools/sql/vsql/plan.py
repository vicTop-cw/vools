# -*- coding: utf-8 -*-
"""vools.sql.vsql.plan — IR(plan.json) schema v1 序列化 / 重装载。

2026-11-24 W2（计划 §3-W2 / §7 12 月 MoonBit 衔接）：
IR 序列化为 plan.json（schema v1，字段定义见 plan_schema.md，字段写死），
12 月的 vsql-mbt 必须能消费同一份 plan.json 并 emit 等价 SQL；
两侧由同一批 golden case 校验（A2.5 round-trip 是 Python 侧的基线）。

plan.json 是**编译期 IR**：变量定义与 SQL 文本保留 $X/${X} 占位符原文，
不烘焙运行时取值；变量求值 / @loop 展开 / 渲染仍由各侧运行时完成。
"""
import json
import os

from .errors import VsqlError
from .parser import Job, Segment, LoopNode, VarDef

__all__ = [
    "SCHEMA_VERSION", "PlanError",
    "job_to_plan", "plan_to_job", "dump_plan", "load_plan",
]

SCHEMA_VERSION = 1


class PlanError(VsqlError):
    """plan.json schema 校验失败。"""


def _loop_mode(node, var_defs):
    """v2 展开策略：变量值编译期可解（`str` 字面量）且按 sep 拆分 ≤100 → static。

    与 vsql-mbt PLAN_DAG_MODES §2.2 同口径（≤100 静态展开，超出/不可解 → dynamic）。
    """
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
    """递归为 loop 节点标注 mode（幂等；决定性的，供 plan 序列化）。"""
    for n in nodes:
        if isinstance(n, LoopNode):
            n.mode = _loop_mode(n, var_defs)
            _annotate_loop_modes(n.body, var_defs)


def job_to_plan(job):
    """Job -> plan dict（schema v1）。字段见 plan_schema.md。"""
    # v2：先为 loop 标注展开策略（static|dynamic），再序列化。
    _annotate_loop_modes(job.nodes, job.var_defs)
    out = {
        "version": SCHEMA_VERSION,
        "src": job.path,
        "base_dir": job.base_dir,
        # v1 追加字段（向前兼容）：模板原文，parallel.run_key 需要；旧读取方忽略。
        "source": getattr(job, "source", "") or "",
        "vars": [
            {
                "name": v.name, "kind": v.kind, "value": v.value,
                "line": v.line, "pg": bool(v.pg), "expr": bool(v.expr),
                # v1 追加可选字段：<~ 文件占位符映射。缺字段 = 无映射（旧 plan 兼容）。
                "mapping": dict(v.mapping or {}),
                # v1 追加（2026-12-02 对齐 vsql-mbt v2）：@run 家族方言与形态。
                #   dialect : sqlite|pg|mysql|oracle|spark|""（配置默认）
                #   run_form: "sql"（<-）| "file"（<~）| ""
                # 旧键 pg/expr/kind 一律保留（读取方仍可只认旧键）。
                "dialect": getattr(v, "dialect", "") or "",
                "run_form": getattr(v, "run_form", "") or "",
            }
            for v in job.var_defs
        ],
        "nodes": _nodes_to_plan(job.nodes),
    }
    # v1 追加（SYNTAX §4.13）：仅在真的声明 --@dep 时落键，
    # 保证无 dep 的旧 golden plan 逐字零漂移（追加字段按真源只读方忽略）。
    if getattr(job, "dep_decls", None):
        out["deps"] = [dict(d) for d in job.dep_decls]
    return out

def plan_to_job(plan):
    """plan dict -> Job（schema 校验失败抛 PlanError）。"""
    if not isinstance(plan, dict):
        raise PlanError("plan.json 顶层必须是对象")
    if plan.get("version") != SCHEMA_VERSION:
        raise PlanError("plan.json version 必须为 %d，实际 %r"
                        % (SCHEMA_VERSION, plan.get("version")))
    for key in ("src", "vars", "nodes"):
        if key not in plan:
            raise PlanError("plan.json 缺少必填字段：%s" % key)

    var_defs = []
    for v in plan["vars"]:
        var_defs.append(VarDef(
            v["name"], v["kind"], v["value"], v.get("line", 0),
            pg=bool(v.get("pg", False)), expr=bool(v.get("expr", False)),
            mapping=dict(v.get("mapping") or {}),
            dialect=v.get("dialect", "") or "",
            run_form=v.get("run_form", "") or ""))

    nodes = _nodes_from_plan(plan["nodes"])
    job = Job(plan["src"], plan.get("base_dir") or "", var_defs, nodes)
    # v1 追加字段（向前兼容）：缺该字段的旧 plan 仍可装载，source 留空。
    job.source = plan.get("source", "") or ""
    job.dep_decls = [dict(d) for d in (plan.get("deps") or [])]
    job.validate()
    return job


def dump_plan(job, path, indent=2):
    """Job -> plan.json 文件；返回 path。"""
    text = json.dumps(job_to_plan(job), indent=indent, ensure_ascii=False)
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text + "\n")
    return path


def load_plan(path):
    """plan.json 文件 -> Job（A2.5 重装载入口）。"""
    with open(path, "r", encoding="utf-8") as f:
        plan = json.load(f)
    return plan_to_job(plan)


# ---------------- 内部：节点树 ----------------

def _nodes_to_plan(nodes):
    out = []
    for n in nodes:
        if isinstance(n, Segment):
            d = {
                # v1 追加（2026-12-02 对齐 vsql-mbt v2）：`@block` 段 kind="block"，
                # 普通段仍为 "segment"（旧读取方按 "segment" 分支不受影响）。
                "kind": "block" if getattr(n, "is_block", False) else "segment",
                "name": n.name,
                "line": n.line,
                "text": n.text,
                "check": bool(n.check),
                "check_mode": n.check_mode,
                "check_opts": n.check_opts or {},
                "save": list(n.save) if n.save else None,
                "loops": [[ln, lv] for ln, lv in n.loops],
                # v1 追加：段修饰与文件级依赖（解析层结构化；规划层消费见 v2 计划）。
                "transforms": list(getattr(n, "transforms", []) or []),
                "sinks": list(getattr(n, "sinks", []) or []),
                "dialect": getattr(n, "dialect", None),
                "after": [dict(d) for d in (getattr(n, "afters", []) or [])],
            }
            # v1 追加（SYNTAX §4.7 / §4.6）：仅实际用到时才落键——堆叠 save
            # 超过一条、或存在 --@include 时；无新形态的旧 golden 逐字零漂移。
            saves = getattr(n, "saves", None) or []
            if len(saves) > 1:
                d["saves"] = [list(s) for s in saves]
            includes = getattr(n, "includes", None) or []
            if includes:
                d["includes"] = list(includes)
            out.append(d)
        elif isinstance(n, LoopNode):
            out.append({
                "kind": "loop",
                "name": n.name, "var": n.var, "sep": n.sep, "line": n.line,
                # v1 追加字段：并行声明（None=串行；""=运行期 engine；非空=固定）
                "parallel_work_id": getattr(n, "parallel_work_id", None),
                # v1 追加（v2）：展开策略 static|dynamic（值编译期可解且 ≤100 → static）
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
        if n["kind"] == "segment":
            seg = Segment(n["text"], n.get("line", 0))
            seg.name = n.get("name")
            seg.check = bool(n.get("check", False))
            seg.check_mode = n.get("check_mode")
            seg.check_opts = n.get("check_opts") or {}
            save = n.get("save")
            seg.save = (save[0], save[1]) if save else None
            # v1 追加键：新 plan 读 saves/includes；缺键的旧 plan 回落到单 save。
            seg.saves = ([tuple(s) for s in n["saves"]] if "saves" in n
                         else ([seg.save] if seg.save else []))
            seg.includes = list(n.get("includes") or [])
            seg.loops = [(p[0], p[1]) for p in (n.get("loops") or [])]
            seg.transforms = list(n.get("transforms") or [])
            seg.sinks = list(n.get("sinks") or [])
            seg.dialect = n.get("dialect")
            seg.afters = [dict(d) for d in (n.get("after") or [])]
            out.append(seg)
        elif n["kind"] == "block":
            # v2：`@block` 段；回读为 Segment + is_block=True（保持 isinstance 语义）
            seg = Segment(n["text"], n.get("line", 0))
            seg.name = n.get("name")
            seg.check = bool(n.get("check", False))
            seg.check_mode = n.get("check_mode")
            seg.check_opts = n.get("check_opts") or {}
            save = n.get("save")
            seg.save = (save[0], save[1]) if save else None
            # v1 追加键：新 plan 读 saves/includes；缺键的旧 plan 回落到单 save。
            seg.saves = ([tuple(s) for s in n["saves"]] if "saves" in n
                         else ([seg.save] if seg.save else []))
            seg.includes = list(n.get("includes") or [])
            seg.loops = [(p[0], p[1]) for p in (n.get("loops") or [])]
            seg.transforms = list(n.get("transforms") or [])
            seg.sinks = list(n.get("sinks") or [])
            seg.dialect = n.get("dialect")
            seg.afters = [dict(d) for d in (n.get("after") or [])]
            seg.is_block = True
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
