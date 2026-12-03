# -*- coding: utf-8 -*-
"""vools.sql.vsql.project — 工程级段序 DAG（对齐 vsql-mbt `emit/dag.mbt`，W6/§3）。

边只来自两个来源（§3.1）：

- **order**：同文件段 k（1-based）→ 段 k+1；
- **after**：显式 `--@after`（对目标文件解析）。

血缘不建边（§4）。本模块**纯计算**：不连库、不执行、不渲染。

节点键 `<file>#<idx>`（§2.3）；`deps` 为**直接前驱**（传递冗余消除后，§3.3
item 2），字典序排序（plan_hash 决定性）。被消除的显式 `after` 边报
`W_AFTER_REDUNDANT`。`--only` 子集提升见 `lift_dag`（§3.3 item 4，
`W_AFTER_PRUNED`）。

错误（`ProjectError.code`）：

- `E_AFTER_UNKNOWN`  `--@after` 指向不存在的文件；
- `E_AFTER_SEG`      `#N` / `#name` 在目标文件里解析不到（列出目标文件全部段）；
- `E_CYCLE`          跨文件成环（报完整路径）。
"""
import os

from .errors import VsqlError
from .lint import lint_with_severity, render_lint_text
from .parser import Segment, compile_file, normalize_dialect

__all__ = [
    "ProjectError", "DagNode", "DagWarn", "DagGraph",
    "build_dag", "lift_dag", "render_dag_text", "dag_to_dict",
    "scan_project", "build_project", "parse_project_yaml", "read_project_yaml",
    "lint_project", "render_project_lint_text", "node_key",
]


class ProjectError(VsqlError):
    """工程级错误；`.code` 为稳定错误码，`str(e)` 形如 `E_XXX: <detail>`。"""

    def __init__(self, code, detail):
        self.code = code
        self.detail = detail
        VsqlError.__init__(self, "%s: %s" % (code, detail))


class DagNode(object):
    """工程级 DAG 的一个节点（稳定键 `key = <file>#<idx>`）。

    SYNTAX §5.3 / §5.5 双轨：稳定 `key` 供旧计划读取路径与金样对拍，
    `semantic_key` 为真源命名形态 `{名}` / `{名}__N`（无名 loop 为
    `loopN__N`）；二者皆确定性生成，golden 文本只看 `key` 故零漂移。
    """

    __slots__ = ("key", "file", "idx", "name", "deps", "semantic_key")

    def __init__(self, key, file, idx, name, deps, semantic_key=None):
        self.key = key
        self.file = file
        self.idx = idx
        self.name = name
        self.deps = list(deps)
        # §5.3：有 @sql/block 名 → {名}；loop 内 → {基名}__N（无名 loopN__N）。
        self.semantic_key = semantic_key or key

    def __repr__(self):
        return "DagNode(%r, deps=%r)" % (self.key, self.deps)


class DagWarn(object):
    """最小化诊断（`W_AFTER_REDUNDANT` / `W_AFTER_PRUNED`）。"""

    __slots__ = ("code", "key", "message")

    def __init__(self, code, key, message):
        self.code = code
        self.key = key
        self.message = message

    def __repr__(self):
        return "DagWarn(%r, %r, %r)" % (self.code, self.key, self.message)


class DagGraph(object):
    """工程级段序 DAG：节点（含直接前驱）+ 最小化告警 + 已解析配置。"""

    def __init__(self, nodes, warnings, dialect="", dialects=None,
                 lint_severity=None, dep_gates=None, jobs=None,
                 lint_reports=None, group_edges=None, loop_groups=None):
        self.nodes = list(nodes)
        self.warnings = list(warnings)
        # SYNTAX §5.5：loop 组边（迭代扇出/汇聚的 barrier 边），加性字段，
        # 不参与 order/after 的传递归约（golden 零漂移）。
        self.group_edges = list(group_edges or [])
        # §5.3：loop 组结构 [{file, name, var, members:[semantic_key], ...}]。
        self.loop_groups = list(loop_groups or [])
        self.dialect = dialect
        self.dialects = list(dialects) if dialects is not None else ["sqlite"]
        self.lint_severity = list(lint_severity or [])
        # SYNTAX §4.13：顶层 --@dep 闸门清单（只声明、不建边）。
        self.dep_gates = list(dep_gates or [])
        # SYNTAX §6：工程源 Job 与按 lint: 配置产出的静态检查报告（生产调用点）。
        self.jobs = list(jobs or [])
        self.lint_reports = list(lint_reports or [])

    def node(self, key):
        for n in self.nodes:
            if n.key == key:
                return n
        return None

    def __repr__(self):
        return "DagGraph(nodes=%d, warnings=%d)" % (
            len(self.nodes), len(self.warnings))


def node_key(file, idx):
    """稳定节点键 `<file>#<idx>`（§2.3）。"""
    return "%s#%d" % (file, idx)


def semantic_node_key(file, seg, idx, loop_idx=1):
    """真源 §5.3 节点命名：有 @sql/block 名 → `{名}`；loop 展开实例 →
    `{名}__N`（无名 loop 自动 `loopN`，即 `loopN__N`）。

    `loop_idx` 为该段在其 loop 展开组内的 1-based 序号（对齐 plan.py
    `_segment_key` 的 `idx_in_loop`）；非循环无名段回退稳定键 `<file>#<idx>`
    （§2.3 显示名，真源未给独立命名）。
    """
    name = getattr(seg, "name", None)
    loops = getattr(seg, "loops", None) or []
    if loops:
        base = name or loops[-1][0]        # 最内层 loop 名（无名已自动 loopN）
        return "%s__%d" % (base, loop_idx)
    if name:
        return name
    return node_key(file, idx)


# ---------------------------------------------------------------- 段清单

def _file_segments(job):
    """Job 的段清单（文档序，含 loop 体内与 block 段；loop 本身不是节点）。"""
    out = []

    def walk(nodes):
        for n in nodes:
            if isinstance(n, Segment):
                out.append(n)
            else:
                walk(getattr(n, "body", None) or [])

    walk(job.nodes)
    return out


def _lookup(registry, file):
    for name, segs in registry:
        if name == file:
            return segs
    return None


def _semantic_index(files):
    """遍历 `[(file, Job)]` 节点树（与 `_file_segments` 同文档序），产出：

    - `keys`   : {稳定键 `<file>#<idx>`: 真源 semantic_key}
    - `loops`  : [{file, name, var, members:[稳定键], enter, exit, ...}]
    - `groups` : [{from, to, kind:"group"}] 加性 barrier 边元数据

    组边不并入 order/after 的传递归约（golden 零漂移），仅作真源 §5.5
    结构对照与下游消费。
    """
    from .parser import LoopNode

    keys = {}
    loop_groups = []
    group_edges = []
    loop_counter = [0]

    def file_walk(name, nodes, file_segs):
        # 先建立 稳定键 -> idx 的反查（file_segs 已含 loop 体内段，文档序）
        idx_of = {}
        for j, s in enumerate(file_segs, 1):
            idx_of[id(s)] = j

        def walk(nodes, loop_path, members_of_loop):
            for n in nodes:
                if isinstance(n, Segment):
                    idx = idx_of.get(id(n), 0)
                    stable = node_key(name, idx)
                    # 组内序号：最内层 loop 的成员计数（§5.3 __N）。
                    loop_idx = 1
                    if loop_path:
                        inner = loop_path[-1]
                        loop_idx = len(members_of_loop.get(inner, [])) + 1
                    keys[stable] = semantic_node_key(name, n, idx, loop_idx)
                    for lp_name in loop_path:
                        members_of_loop.setdefault(lp_name, []).append(stable)
                elif isinstance(n, LoopNode):
                    loop_counter[0] += 1
                    lname = n.name or ("loop%d" % loop_counter[0])
                    members = []
                    walk(n.body, loop_path + [lname], {lname: members})
                    # 组内成员按顺序串成 barrier 的边元数据（加性）。
                    for a, b in zip(members, members[1:]):
                        group_edges.append({"from": a, "to": b,
                                            "kind": "group", "loop": lname})
                    loop_groups.append({
                        "file": name, "name": lname, "var": n.var,
                        "sep": n.sep, "members": members,
                        "parallel_work_id": getattr(n, "parallel_work_id", None),
                    })
                else:
                    walk(getattr(n, "body", None) or [], loop_path, members_of_loop)

        walk(nodes, [], {})

    for name, job in files:
        file_walk(name, job.nodes, _file_segments(job))
    return keys, loop_groups, group_edges


def _resolve_ref(segs, ref):
    """把 `#N`（1-based 序号）或 `#<段名>` 解析为 1-based 序号；None=未命中。"""
    if ref.isdigit():
        n = int(ref)
        return n if 1 <= n <= len(segs) else None
    for j, s in enumerate(segs, 1):
        if getattr(s, "name", None) == ref:
            return j
    return None


def _after_seg_detail(file, segs):
    """`E_AFTER_SEG` 的 detail：`<file> has segments: 1:<名或 file#1> ...`。"""
    parts = []
    for j, s in enumerate(segs, 1):
        nm = getattr(s, "name", None)
        parts.append(" %d:%s" % (j, nm if nm else "%s#%d" % (file, j)))
    return "%s has segments:%s" % (file, "".join(parts))


# ---------------------------------------------------------------- DAG

def build_dag(files):
    """从 `[(file, Job), ...]` 构建工程级段序 DAG。

    返回 `DagGraph`（可能含 `W_AFTER_REDUNDANT` 告警）；错误抛 `ProjectError`
    （`E_AFTER_UNKNOWN` / `E_AFTER_SEG` / `E_CYCLE`）。
    """
    registry = [(name, _file_segments(job)) for name, job in files]

    # SYNTAX §5.3/§5.5：真源语义键 + loop 组边（加性，不改 order/after 归约）。
    semantic_keys, loop_groups, group_edges = _semantic_index(files)

    # SYNTAX §4.13：--@dep 只进闸门清单，绝不参与下方建边。
    dep_gates = []
    for name, job in files:
        for d in (getattr(job, "dep_decls", None) or []):
            dep_gates.append({"file": name, "dep": d.get("raw", ""),
                              "line": d.get("line", 0)})

    edges = []                  # [(from, to, is_after)]，按 (from,to) 去重
    edge_set = set()
    after_set = set()           # 显式 after 的 (from,to) 对（去重）

    def push_edge(u, v, is_after):
        if (u, v) in edge_set:
            return
        edge_set.add((u, v))
        edges.append((u, v, is_after))

    # order 边：同文件段 k -> k+1
    for name, segs in registry:
        for i in range(1, len(segs)):
            push_edge(node_key(name, i), node_key(name, i + 1), False)

    # after 边：对目标文件解析
    for name, segs in registry:
        for i, seg in enumerate(segs, 1):
            for a in (getattr(seg, "afters", None) or []):
                target_name = a["file"]
                tsegs = _lookup(registry, target_name)
                if tsegs is None:
                    raise ProjectError(
                        "E_AFTER_UNKNOWN",
                        "%s#%d -> unknown file %s" % (name, i, target_name))
                fk = node_key(name, i)
                refs = a.get("segs") or []
                if not refs:
                    # 裸文件：目标文件每个节点都是前驱（最小化后收敛到 sink）。
                    for j in range(1, len(tsegs) + 1):
                        tk = node_key(target_name, j)
                        push_edge(tk, fk, True)
                        after_set.add((tk, fk))
                else:
                    for r in refs:
                        tj = _resolve_ref(tsegs, r)
                        if tj is None:
                            raise ProjectError(
                                "E_AFTER_SEG",
                                _after_seg_detail(target_name, tsegs))
                        tk = node_key(target_name, tj)
                        push_edge(tk, fk, True)
                        after_set.add((tk, fk))

    # 环检查（E_CYCLE 报完整路径）
    cycle = _find_cycle(edges)
    if cycle is not None:
        raise ProjectError("E_CYCLE", " -> ".join(cycle))

    # 传递冗余消除（§3.3 item 2）：存在另一条 u->..->v 路径则丢弃 u->v；
    # 丢弃的显式 after 边报 W_AFTER_REDUNDANT。
    kept = []
    warnings = []
    for (u, v, is_after) in edges:
        if _reaches(edges, u, v):
            if (u, v) in after_set:
                warnings.append(DagWarn(
                    "W_AFTER_REDUNDANT", v,
                    "edge %s -> %s removed (redundant)" % (u, v)))
        else:
            kept.append((u, v, is_after))

    # 直接前驱，字典序（§3.3 item 3）
    nodes = []
    for name, segs in registry:
        for j, seg in enumerate(segs, 1):
            key = node_key(name, j)
            deps = sorted(e[0] for e in kept if e[1] == key)
            nodes.append(DagNode(key, name, j,
                                 getattr(seg, "name", None) or "", deps,
                                 semantic_key=semantic_keys.get(key)))
    return DagGraph(nodes, warnings, dep_gates=dep_gates,
                    group_edges=group_edges, loop_groups=loop_groups)


def _reaches(edges, src, dst):
    """不打 (src,dst) 这条边时，dst 是否可由 src 到达（传递归约判定）。"""
    return _dfs_reach(edges, src, dst, dst, src)


def _dfs_reach(edges, skip_from, skip_to, target, cur):
    for (u, v, _a) in edges:
        if u != cur:
            continue
        if u == skip_from and v == skip_to:
            continue
        if v == target:
            return True
        if _dfs_reach(edges, skip_from, skip_to, target, v):
            return True
    return False


def _find_cycle(edges):
    starts = []
    for (u, _v, _a) in edges:
        if u not in starts:
            starts.append(u)
    for s in starts:
        path = [s]
        got = _cycle_dfs(edges, s, s, path)
        if got is not None:
            return got
    return None


def _cycle_dfs(edges, root, cur, path):
    for (u, v, _a) in edges:
        if u != cur:
            continue
        if v == root:
            return list(path) + [root]
        if v in path:
            continue
        path.append(v)
        got = _cycle_dfs(edges, root, v, path)
        if got is not None:
            return got
        path.pop()
    return None


# ---------------------------------------------------------------- --only 提升

def _deps_of(nodes, key):
    for n in nodes:
        if n.key == key:
            return n.deps
    return []


def _key_in(key, keys):
    return key in keys


def _nearest_ancestors(nodes, start, only):
    out = []
    visited = [start]
    queue = list(_deps_of(nodes, start))
    i = 0
    while i < len(queue):
        cur = queue[i]
        i += 1
        if cur in visited:
            continue
        visited.append(cur)
        if cur in only:
            if cur not in out:
                out.append(cur)
        else:
            for d in _deps_of(nodes, cur):
                queue.append(d)
    return sorted(out)


def lift_dag(graph, only):
    """`--only` 子集提升（§3.3 item 4）：把子集外的前驱沿链上溯到最近存活祖先；
    无存活祖先则丢边并报 `W_AFTER_PRUNED`。未知 `only` 键忽略。"""
    only = list(only)
    warnings = list(graph.warnings)
    nodes = []
    for key in only:
        n = graph.node(key)
        if n is None:
            continue
        deps = []
        for d in n.deps:
            if d in only:
                if d not in deps:
                    deps.append(d)
            else:
                anc = _nearest_ancestors(graph.nodes, d, only)
                if not anc:
                    warnings.append(DagWarn(
                        "W_AFTER_PRUNED", n.key,
                        "edge %s -> %s pruned (no surviving ancestor)"
                        % (d, n.key)))
                else:
                    for a in anc:
                        if a not in deps:
                            deps.append(a)
        deps.sort()
        nodes.append(DagNode(n.key, n.file, n.idx, n.name, deps,
                             semantic_key=n.semantic_key))
    return DagGraph(nodes, warnings, graph.dialect, graph.dialects,
                    graph.lint_severity, group_edges=graph.group_edges,
                    loop_groups=graph.loop_groups)


# ---------------------------------------------------------------- 渲染

def render_dag_text(graph):
    """确定性文本形态（工程金样口径）：节点行 `key deps: <dep> ...`，
    告警行 `W <code> <key> <message>`。"""
    lines = []
    for n in graph.nodes:
        lines.append(n.key + " deps:" + "".join(" " + d for d in n.deps))
    for w in graph.warnings:
        lines.append("W %s %s %s" % (w.code, w.key, w.message))
    return "".join(l + "\n" for l in lines)


def dag_to_dict(graph):
    """DAG 的 JSON 视图（plan 侧 `nodes` / `warnings`，§6）。"""
    return {
        "nodes": [
            {"key": n.key, "semantic_key": n.semantic_key,
             "file": n.file, "idx": n.idx, "name": n.name,
             "deps": list(n.deps)}
            for n in graph.nodes
        ],
        "warnings": [
            {"code": w.code, "key": w.key, "message": w.message}
            for w in graph.warnings
        ],
        # SYNTAX §5.5 加性字段（旧读取方忽略未知键）。
        "group_edges": [dict(d) for d in graph.group_edges],
        "loop_groups": [dict(d) for d in graph.loop_groups],
    }


# ---------------------------------------------------------------- 工程扫描

def parse_project_yaml(content):
    """解析最小 YAML 子集（对齐 vsql-mbt `core/config.mbt` §13）。

    支持 `dialect:` / `dialects:`（2 空格缩进 = 方言名，更深 = 跳过）/
    `lint:`（`<CODE>: error|warning`）。未知顶层键忽略；非空且无 `:` 的行
    抛 `E_RUN_CONFIG`。返回 `{"dialect","dialects","lint_severity"}`。
    """
    dialects = ["sqlite"]
    dialect = ""
    lint_severity = []
    in_dialects = False
    in_lint = False
    for line in content.split("\n"):
        t = line.strip()
        if not t or t.startswith("#"):
            continue
        indented = line.startswith(" ") or line.startswith("\t")
        if indented:
            if in_lint:
                if ":" in t:
                    k, _, v = t.partition(":")
                    k, v = k.strip(), v.strip()
                    if k and v in ("error", "warning"):
                        lint_severity.append((k, v))
            elif in_dialects:
                spaces = len(line) - len(line.lstrip(" "))
                if spaces <= 2 and ":" in t:
                    name = normalize_dialect(t.partition(":")[0].strip())
                    if name and name not in dialects:
                        dialects.append(name)
            continue
        if t == "dialects:":
            in_dialects, in_lint = True, False
            continue
        if t == "lint:":
            in_lint, in_dialects = True, False
            continue
        in_dialects = in_lint = False
        if ":" not in t:
            raise ProjectError("E_RUN_CONFIG",
                               "malformed config line: " + t)
        key, _, value = t.partition(":")
        key, value = key.strip(), value.strip()
        if key == "dialect":
            if not value:
                raise ProjectError("E_RUN_CONFIG", "dialect key has an empty value")
            dialect = normalize_dialect(value)
    return {
        "dialect": dialect or "sqlite",
        "dialects": dialects,
        "lint_severity": lint_severity,
    }


def read_project_yaml(root, config_path=None):
    """SYNTAX §1 方言发现顺序：`--config` > `<root>/project.yaml` > `~/.vsql/config.yaml`。

    首个存在的文件生效；三者皆无 → 默认配置（sqlite）。
    """
    candidates = []
    if config_path:
        candidates.append(config_path)
    candidates.append(os.path.join(root, "project.yaml"))
    candidates.append(os.path.join(os.path.expanduser("~"), ".vsql", "config.yaml"))
    for path in candidates:
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                return parse_project_yaml(f.read())
    return parse_project_yaml("")


def scan_project(root):
    """递归扫描 `<root>/**/*.vsql`，返回 `[(rel_posix_path, Job), ...]`（按路径序）。"""
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for fn in sorted(filenames):
            if fn.endswith(".vsql"):
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, root).replace(os.sep, "/")
                out.append((rel, compile_file(full)))
    out.sort(key=lambda t: t[0])
    return out


def build_project(root, dialect=None, config_path=None):
    """工程级构建：扫配置与 `**/*.vsql` → 段序 DAG。

    `dialect` 未给时用配置发现顺序（§1）解析出的 `dialect`（缺省 sqlite）。
    返回 `DagGraph`（含已解析配置）。跨文件 plan 合并为后续切片。
    """
    cfg = read_project_yaml(root, config_path)
    files = scan_project(root)
    graph = build_dag(files)
    graph.dialect = dialect if dialect is not None else cfg["dialect"]
    graph.dialects = cfg["dialects"]
    graph.lint_severity = cfg["lint_severity"]
    graph.jobs = files
    # SYNTAX §6：配置的生产消费点——不再让 lint: 空转。
    lint_project(graph)
    return graph


def lint_project(graph):
    """SYNTAX §6：`graph.lint_severity` → `lint_with_severity` 的生产调用点。

    逐 Job 产出 `(file, report)`，同时把可用方言集传入 lint（W_DIALECT_UNKNOWN）。
    parser 硬错码保持 error 级、fail-closed 不改；此处只调 finding 级别。
    """
    out = []
    for file, job in graph.jobs:
        out.append((file, lint_with_severity(
            job, graph.lint_severity, graph.dialects)))
    graph.lint_reports = out
    return out


def render_project_lint_text(graph):
    """工程级 lint 文本：`<file>: <render_lint_text(report)>`。"""
    lines = []
    for file, report in graph.lint_reports:
        lines.append("%s: %s" % (file, render_lint_text(report)))
    return "\n".join(lines) + "\n"
