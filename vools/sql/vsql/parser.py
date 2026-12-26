# -*- coding: utf-8 -*-
"""vools.sql.vsql.parser — 带注解的 SQL 文件解析器（P0 + P1-lite）。

搬迁自 Clip 真源 D:/work/Clip/Jump/common/vsql.py
（2026-11-24 W2，计划 §3-W2；只读搬迁拆分，@var/@loop/@check/@sql/@save
注解解析 -> IR（VarDef/Segment/LoopNode/Job），对外 compile_text / compile_file
签名与行为不变）。

DSL（薄层，注解全部可选；纯 SQL 可直接运行）：
    --@var {
        NAME <- 'literal' ;          # 字符串
        MD   <~ 'path.sql' ;         # 文件内容
        MONS <- get_months(run_date, 3) ;   # 单行表达式，结果转 str
        --@run M <- 'select ds from db.dim' ;   # 执行 SQL 取值（逗号拼接）
        --@run MD2 <~ 'path.sql' ;   # 读文件后立即执行
        --@run_pg R <~ 'fx.sql' ;    # 走 vPg
    }

    --@check                         # 依赖闸门（depgate，默认）：自动提取本段依赖表，
                                     #   走 tb_meta 探针（先查当日缓存，未命中才探测落盘），
                                     #   倒排分区 >= 执行日才放行
    --@depgate                       # 同 --@check（推荐写法，见名知意）
    --@check need=20261112           # 覆盖期望日期（need > run_date > 生产当日，统一 yyyymmdd）
    --@check wait(interval=120, timeout=1800)
    --@check skip
    --@check result=off              # depgate 放行后不做结果核验
    --@check assert expect=>0        # 只读断言（单行单列，不执行业务）
    --@resgate [min=1 max=.. expect=>0]   # 结果核验（resgate）：产出 DataFrame/写入行数核验
    --@check result [min=1]          # 同 --@resgate
    --@sql load_month                # 段命名（文件内唯一）
    --@save dir:'/path/dir'          # 渲染后的 SQL 文本落盘（必须给路径）
    insert overwrite table db.t ... ;

    --@loop mon_loop(DSS) {
        --@check
        --@sql probe
        select ... where ds='${DSS}' ;
    }

    --@loop mon_loop(DSS) parallel_work_id="" {     # 并行模式（PG 任务表）
        ...                                          # 交给 vools.sql.vsql.parallel
    }                                                # parallel_work_id 只能写最外层
    --@render none | vars=A,B | auto                 # 段级渲染闸（对齐 Clip 2026-12-15）

Python 3.6 兼容：不用 f-string / 海象 / dataclasses。
"""
import argparse
import json
import os
import re
import sys
import textwrap

from .errors import (
    VsqlError, ParseError, MissingVar, CheckFailed, Unsupported,
)
from .runtime import (
    CTX, Runtime, default_runtime, deps_of, split_statements, guard_readonly,
    strip_sql_noise, RunRejected, RunShapeError, AssertShapeError, AssertFailed,
    render_sites, format_render_plan, check_render_declaration,
    verify_rendered_sql, RenderGuardError,
    protect_render_literals, restore_render_literals,
)

__all__ = [
    "VsqlError", "ParseError", "MissingVar", "CheckFailed", "Unsupported",
    "Segment", "LoopNode", "VarDef", "Job", "compile_file", "compile_text",
    "run_vsql", "available_dialects", "main",
]


# ---------------------------------------------------------------- 模型

class VarDef(object):
    def __init__(self, name, kind, value, line, pg=False, expr=False, mapping=None,
                 dialect="", run_form=""):
        self.name = name
        self.kind = kind          # str / file / expr / run / run_file
        self.value = value
        self.line = line
        self.pg = pg              # @run_pg（兼容保留；等价 dialect == "pg"）
        self.expr = expr          # @run 的 SQL 是表达式（需 eval）
        self.mapping = mapping or {}   # <~ 文件占位符映射 {模板里的名字: 替换文本}
        # v2（2026-12-02 对齐 vsql-mbt）：@run 家族方言与形态。
        #   dialect  : sqlite | pg | mysql | oracle | spark | ""（配置默认）
        #   run_form : "sql"（<-）| "file"（<~）| ""（非 run）
        self.dialect = dialect
        self.run_form = run_form


class Segment(object):
    def __init__(self, text, line):
        self.text = text
        self.line = line
        self.name = None
        self.render_decl = None   # None=auto | none | vars=a,b
        self.check = False
        self.check_mode = None    # 'meta' | 'assert'
        self.check_opts = {}
        self.save = None          # 兼容视图：首条 (mode, target)；mode: dir | file
        # SYNTAX §4.7：一段可堆叠多条 --@save，单条永远只产一个文件。
        self.saves = []           # [(mode, target), ...] 声明顺序
        # SYNTAX §4.6：片段内联（render 期读入并参与统一变量替换；不兼任段名）。
        self.includes = []        # [path, ...] 声明顺序
        self.loops = []           # 外层 [(loop_name, var)]（编译期已知）
        # v2（2026-12-02 对齐 vsql-mbt）：`@block NAME { ... --}` 产出的原子段。
        # 段内多语句合并为一个节点，执行期顺序跑；plan.json 侧只在 v2 追加
        # `kind="block"`（见 PLAN_vsql_align_mbt_v2_20261202.md S11），此处先留标记，
        # 不改变既有 plan v1 输出（零金样漂移）。
        self.is_block = False
        # v2：`--@after` 文件级依赖（吸附紧随段，堆叠去重）。解析层只做结构化，
        # 跨文件解析与建图属工程级切片；plan.json 暂不序列化（S11）→ plan v1 零漂移。
        self.afters = []
        # v2：`--@transform` / `--@sink` / `--@dialect` 段修饰（只结构化与校验；
        # 不导入函数、不连库、不写文件）。plan.json 追加键见 S11。
        self.transforms = []      # [spec 原文]，按声明顺序（可链式多次）
        self.sinks = []           # [spec 原文]，多出口
        self.dialect = None       # 归一后的方言名或 None

    def loop_display(self, vals):
        """{'DSS': '202601'} -> {'mon_loop': '202601'}（按 loop 名展示/命名）。"""
        out = {}
        for lname, var in self.loops:
            if var in vals:
                out[lname] = vals[var]
        for k, v in vals.items():
            if k not in [x[1] for x in self.loops]:
                out[k] = v
        return out


class LoopNode(object):
    def __init__(self, name, var, sep, line, parallel_work_id=None):
        self.name = name
        self.var = var
        self.sep = sep
        self.line = line
        # Clip 2026-12-21：闭合行号（1-based），供 IR/plan 对拍与工具定位。
        self.end_line = -1
        # parallel_work_id（对齐 Clip 真源 vsql.py:112-119，三态语义）：
        #   None = 未声明（串行，行为完全不变）
        #   ""   = 启用并行，engine 标识由运行期决定（--engine-id / VSQ_ENGINE_ID）
        #   非空 = 固定 engine 标识（单机调试用，生产建议用 --engine-id 覆盖）
        self.parallel_work_id = parallel_work_id
        self.body = []


_AFTER_RE = re.compile(r"^([^#\s]+)(?:#(.*))?$", re.S)


def _split_top_commas(s):
    """按顶层逗号切分（`[...]` 内的逗号属段列表，不切）。"""
    out = []
    cur = []
    depth = 0
    for ch in s:
        if ch == "[":
            depth += 1
        elif ch == "]":
            if depth > 0:
                depth -= 1
        if ch == "," and depth == 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return out


def _check_seg_ref(item, ln, path, whole):
    """段引用合法性（v2）：`N`（≥1、无前导零）或段名（无空格/方括号/#）。"""
    if re.search(r"[\s\[\]#]", item):
        raise ParseError(
            "%s:%d  [E_AFTER_SYNTAX] --@after 段引用非法：%s（在 %s）"
            % (path, ln, item, whole))
    if item[0] in ("-", "+"):
        raise ParseError(
            "%s:%d  [E_AFTER_SEG] --@after 段号必须 ≥1（不允许符号）：%s"
            % (path, ln, item))
    if item[0].isdigit():
        ok = item.isdigit() and int(item) >= 1 and (len(item) == 1 or item[0] != "0")
        if not ok:
            raise ParseError(
                "%s:%d  [E_AFTER_SEG] --@after 段号必须 ≥1 且无前导零：%s"
                % (path, ln, item))


def _parse_after(rest, ln, path):
    """解析 `--@after`（v2，对齐 vsql-mbt）。

    语法：`--@after <target>[, <target>]*`，
    `target := file | file#N | file#[N,..] | file#<段名>`。
    返回 [{file, segs}]（去重保序）；错误码随信息前缀携带。
    """
    if not rest.strip():
        raise ParseError(
            "%s:%d  [E_AFTER_SYNTAX] --@after 需要目标" % (path, ln))
    out = []
    for piece in _split_top_commas(rest):
        t = piece.strip()
        if not t:
            raise ParseError(
                "%s:%d  [E_AFTER_SYNTAX] --@after 目标为空" % (path, ln))
        if "#" in t:
            file_part, seg_part = t.split("#", 1)
        else:
            file_part, seg_part = t, None
        file_part = file_part.strip()
        seg_part = None if seg_part is None else seg_part.strip()
        if not file_part:
            raise ParseError(
                "%s:%d  [E_AFTER_SYNTAX] --@after 目标缺少文件名：%s"
                % (path, ln, t))
        if file_part[0] in ("/", "\\") or (
                len(file_part) > 1 and file_part[1] == ":"):
            raise ParseError(
                "%s:%d  [E_AFTER_OUTSIDE] --@after 目标必须是工程内相对路径：%s"
                % (path, ln, file_part))
        if re.search(r"\s", file_part):
            raise ParseError(
                "%s:%d  [E_AFTER_SYNTAX] --@after 文件名不得含空格：%s"
                % (path, ln, t))
        segs = []
        if seg_part is not None:
            if not seg_part:
                raise ParseError(
                    "%s:%d  [E_AFTER_SYNTAX] --@after `#` 后缺少段引用：%s"
                    % (path, ln, t))
            if seg_part.startswith("["):
                if not seg_part.endswith("]"):
                    raise ParseError(
                        "%s:%d  [E_AFTER_SYNTAX] --@after 段列表必须以 `]` 结束：%s"
                        % (path, ln, t))
                for item in seg_part[1:-1].split(","):
                    it = item.strip()
                    if not it:
                        raise ParseError(
                            "%s:%d  [E_AFTER_SYNTAX] --@after 段列表有空元素：%s"
                            % (path, ln, t))
                    _check_seg_ref(it, ln, path, t)
                    segs.append(it)
            else:
                _check_seg_ref(seg_part, ln, path, t)
                segs.append(seg_part)
        out.append({"file": file_part, "segs": segs})
    seen = set()
    uniq = []
    for d in out:
        key = (d["file"], tuple(d["segs"]))
        if key in seen:
            continue
        seen.add(key)
        uniq.append(d)
    return uniq


_SINK_ENDPOINTS = ("hive", "pg", "mail", "parquet")
_SINK_MODES = ("overwrite", "append")
_SINK_ALGOS = ("lzma", "gzip", "bz2")
_TRANSFORM_PY = re.compile(
    r"^py:([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\.([A-Za-z_]\w*)$")
_DIALECT_ALIAS = {"sparksql": "spark", "postgres": "pg", "postgresql": "pg"}
_DIALECTS = ("spark", "pg", "sqlite", "mysql", "oracle")


def normalize_dialect(name):
    """SYNTAX §1 方言注册表名字归一：sparksql→spark、postgres|postgresql→pg。"""
    n = (name or "").strip().lower()
    return _DIALECT_ALIAS.get(n, n)


def available_dialects():
    """当前 Python 包可识别的方言集（vools 以 Runtime.configured_dialects
    为主；静态注册表兜底，不读取 Clip 的私有生产配置）。"""
    out = []
    try:
        for d in default_runtime().configured_dialects():
            if d not in out:
                out.append(d)
    except Exception:
        pass
    for d in _DIALECTS:
        if d not in out:
            out.append(d)
    return out


def _parse_transform_spec(spec, ln, path):
    """`--@transform`（v2，对齐 vsql-mbt / PLAN_SYNC_SINK_TRANSFORM_DIALECT）。

    形态 A：`py:<module>.<func>`；形态 B：`col=<name> [type=<dtype> | as=<new>]`。
    只做形态校验，**不导入、不执行**（本仓红线：静态层）。
    """
    s = spec.strip()
    if not s:
        raise ParseError("%s:%d  [E_TRANSFORM_EMPTY] --@transform 需要 spec"
                         % (path, ln))
    if s.startswith("py:"):
        if not _TRANSFORM_PY.match(s):
            raise ParseError(
                "%s:%d  [E_TRANSFORM_VALUE] py: 后应为 <module>.<func>（非空标识符链）：%s"
                % (path, ln, s))
        return s
    kv = {}
    for tok in s.split():
        if "=" not in tok:
            raise ParseError(
                "%s:%d  [E_TRANSFORM_PARAM] --@transform 只支持 `py:...` 或 k=v：%s"
                % (path, ln, s))
        k, _, v = tok.partition("=")
        k = k.strip().lower()
        v = v.strip()
        if k not in ("col", "type", "as"):
            raise ParseError(
                "%s:%d  [E_TRANSFORM_PARAM] --@transform 未知键：%s" % (path, ln, k))
        if not v:
            raise ParseError(
                "%s:%d  [E_TRANSFORM_VALUE] --@transform 键 %s 缺值" % (path, ln, k))
        kv[k] = v
    if "col" not in kv:
        raise ParseError(
            "%s:%d  [E_TRANSFORM_VALUE] --@transform 形态 B 需要 col=" % (path, ln))
    if "type" in kv and "as" in kv:
        raise ParseError(
            "%s:%d  [E_TRANSFORM_PARAM] --@transform 的 type 与 as 互斥" % (path, ln))
    return s


def _parse_sink_spec(spec, ln, path):
    """`--@sink`（v2）：`<endpoint>:<target> [k=v ...]`；只校验，不连库不写文件。

    2026-12-15 对齐 vsql-mbt R197（f97480f）：endpoint 白名单与 per-endpoint
    参数键约束放宽为**结构化透传**——hive|pg|mail|parquet 之外的扩展端点
    （xlsx/task 等）与扩展键（task/batch/sheet/note/max_rows 等）不再拒绝，
    编译器保留执行元数据、由执行器消费。仅保留：空 spec/缺 target 的形态
    检查，及 mode/algo/name 三个具名键的值域校验（有真实值域约束）。
    """
    s = spec.strip()
    if not s:
        raise ParseError("%s:%d  [E_SINK_EMPTY] --@sink 需要 `<endpoint>:<target>`"
                         % (path, ln))
    if ":" not in s:
        raise ParseError(
            "%s:%d  [E_SINK_UNKNOWN] --@sink 需 `<endpoint>:<target>`：%s" % (path, ln, s))
    endpoint, _, rest = s.partition(":")
    endpoint = endpoint.strip().lower()
    if not endpoint:
        raise ParseError(
            "%s:%d  [E_SINK_UNKNOWN] --@sink 缺少端点：%s" % (path, ln, s))
    parts = rest.strip().split()
    if not parts or not parts[0]:
        raise ParseError(
            "%s:%d  [E_SINK_VALUE] --@sink 缺少 target：%s" % (path, ln, s))
    kv = {}
    for tok in parts[1:]:
        if "=" not in tok:
            raise ParseError(
                "%s:%d  [E_SINK_PARAM] --@sink 参数须为 k=v：%s" % (path, ln, tok))
        k, _, v = tok.partition("=")
        k = k.strip().lower()
        v = v.strip()
        if k == "mode":
            if v not in _SINK_MODES:
                raise ParseError(
                    "%s:%d  [E_SINK_MODE] mode 必须是 overwrite|append：%s" % (path, ln, v))
        elif k == "algo":
            if v not in _SINK_ALGOS:
                raise ParseError(
                    "%s:%d  [E_SINK_MODE] algo 必须是 lzma|gzip|bz2：%s" % (path, ln, v))
        elif k == "name":
            if not v:
                raise ParseError(
                    "%s:%d  [E_SINK_VALUE] name 不能为空：%s" % (path, ln, s))
        else:
            # R197：扩展键（task/batch/sheet/note/max_rows 等）结构化透传，
            # 由执行器消费——不再 E_SINK_PARAM。
            pass
        kv[k] = v
    return s


def _parse_dialect_spec(name, ln, path):
    """`--@dialect`（v2）：归一别名并校验合法集；不做可用性判断。"""
    raw = name.strip().lower()
    if not raw or not re.match(r"^[A-Za-z_]\w*$", raw):
        raise ParseError(
            "%s:%d  [E_DIALECT_SYNTAX] --@dialect 需要单个标识符：%s" % (path, ln, name))
    n = normalize_dialect(raw)
    if n not in _DIALECTS:
        # SYNTAX §4.12：静态层名字合法性违反报 E_DIALECT_SYNTAX；
        # "未配置 runtime" 属运行期 E_DIALECT_RUNTIME、软警告属 W_DIALECT_UNKNOWN。
        raise ParseError(
            "%s:%d  [E_DIALECT_SYNTAX] 未知方言：%s（静态可用：%s）"
            % (path, ln, name, "|".join(_DIALECTS)))
    return n


class _BlockMark(object):
    """`@block` 的栈标记（v2）：只用于跟踪块深度与报错行号。

    不进入 nodes（块体产出一个 Segment），因此不需要 body。
    """

    def __init__(self, name, line):
        self.name = name
        self.line = line


# ---------------------------------------------------------------- 解析

_ANN = re.compile(r"^@([A-Za-z_]+)\b(.*)$")
_VAR_DEF = re.compile(r"^([A-Za-z_]\w*)\s*(<-|<~)\s*(.+)$", re.S)
# 对齐 Clip：group(4) 收容 ")" 之后的行尾（{ 或 KV 选项），由下方逻辑自行判定
_LOOP = re.compile(
    r"^\s*([A-Za-z_]\w*)?\s*\(\s*([A-Za-z_]\w*)\s*(?:,\s*'(.+?)'\s*)?\)\s*(.*)$")
_LOOP_KV = re.compile(r'([A-Za-z_]\w*)\s*=\s*"([^"]*)"')
_NAME = re.compile(r"^[A-Za-z_]\w*$")


def _unquote(s):
    s = s.strip()
    if len(s) >= 2 and s[0] == "'" and s[-1] == "'":
        return s[1:-1].replace("\\'", "'").replace("\\\\", "\\")
    return None


def _ann(raw):
    """返回 (名字, 余下内容) 或 None；支持 @x 与 --@x。"""
    s = raw.lstrip()
    if s.startswith("--"):
        s = s[2:].lstrip()
    m = _ANN.match(s)
    if not m:
        return None
    return m.group(1).lower(), m.group(2).strip()


def compile_text(text, path="<text>"):
    lines = text.splitlines()
    n = len(lines)
    base_dir = os.path.dirname(os.path.abspath(path)) if path != "<text>" else os.getcwd()

    root = []
    stack = []                 # [(container_list, kind, obj)]
    var_defs = []

    pending = {"check": None, "name": None, "save": None, "saves": None,
               "includes": None, "block": None, "after": None, "render": None,
               "transforms": None, "sinks": None, "dialect": None}
    dep_decls = []               # SYNTAX §4.13：顶层 --@dep（进闸门清单、不建边）
    buf = []
    buf_line = 0

    def has_sql(lines):
        """只有注释/空白不算 SQL 段（注释会保留，粘到下一段）。"""
        return bool(strip_sql_noise("\n".join(lines)).strip())

    def flush():
        nonlocal buf, buf_line
        if not has_sql(buf):
            return                      # 没有 SQL 文本：保留 pending，继续等下一段
        body = textwrap.dedent("\n".join(buf).strip("\n"))
        if body.strip():
            seg = Segment(body, buf_line)
            ck = pending["check"] or {}
            seg.check = bool(ck)
            seg.check_mode = ck.get("mode")
            seg.check_opts = ck
            seg.name = pending["name"]
            seg.render_decl = pending["render"]
            saves = list(pending["saves"] or [])
            seg.saves = saves
            seg.save = saves[0] if saves else None   # 兼容视图（旧代码/旧 golden）
            seg.includes = list(pending["includes"] or [])
            seg.is_block = bool(pending.get("block"))
            seg.afters = pending["after"] or []
            seg.transforms = pending["transforms"] or []
            seg.sinks = pending["sinks"] or []
            seg.dialect = pending["dialect"]
            seg.loops = [(o.name, o.var) for (_, k, o) in stack if k == "loop"]
            stack[-1][0].append(seg) if stack else root.append(seg)
        buf = []
        buf_line = 0
        pending["check"] = None
        pending["name"] = None
        pending["save"] = None
        pending["saves"] = None
        pending["includes"] = None
        pending["block"] = None
        pending["after"] = None
        pending["render"] = None
        pending["transforms"] = None
        pending["sinks"] = None
        pending["dialect"] = None

    def cur_container():
        return stack[-1][0] if stack else root

    def err(msg, ln):
        raise ParseError("%s:%d  %s" % (path, ln, msg))

    i = 0
    while i < n:
        raw = lines[i]
        ln = i + 1
        a = _ann(raw)

        if a is None:
            s = raw.strip()
            # 统一终结符（v2，对齐 vsql-mbt）：`}`（现网）与 `--}` 等价；
            # `--}` 同行之前的文本仍属块体（支持 `SELECT 1; --}` 内联形态）。
            term = None
            tail = ""
            if s.startswith("}"):
                term = "}"
            elif s == "--}":
                term = "--}"
            elif s.endswith("--}"):
                term = "--}"
                tail = s[:-3].rstrip()
            if stack and term is not None:
                if tail:
                    if not buf:
                        buf_line = ln
                    buf.append(tail)
                if not has_sql(buf) and (
                        pending["check"] or pending["name"] or pending["saves"]
                        or pending["includes"] or pending["render"]):
                    err("修饰符没有作用到任何 SQL 段（块结尾前缺少 SQL）", ln)
                flush()
                popped = stack.pop()
                if len(popped) >= 3 and popped[1] == "loop":
                    popped[2].end_line = ln
                i += 1
                continue
            if term == "--}" and not stack:
                err("`--}` 没有匹配的块（@loop / @var / @block）", ln)
            if not buf:
                buf_line = ln
            buf.append(raw)
            i += 1
            continue

        name, rest = a

        # `@block` 体内应为纯 SQL：出现任何注解即报错（与 @var 体内口径一致）
        if stack and stack[-1][1] == "block" and name != "block":
            raise Unsupported(
                "%s:%d  @block 体内不支持注解 @%s（块体应为纯 SQL）"
                % (path, ln, name))

        # SYNTAX §1：`--@endloop` 是 loop 收尾的兼容形态——真正触发弹栈，
        # 与 `--}` 对同一 loop 等效；无匹配 loop（或栈顶不是 loop）报 E_LOOP_UNCLOSED。
        if name == "endloop":
            if not stack or stack[-1][1] != "loop":
                # 悬挂形态：解析不失败（语料仍可解析），保留原文由 lint 报
                # E_LOOP_UNCLOSED（SYNTAX §6）；与真配对弹栈路径明确区分。
                if not buf:
                    buf_line = ln
                buf.append(raw)
                i += 1
                continue
            if not has_sql(buf) and (
                    pending["check"] or pending["name"] or pending["saves"]
                    or pending["includes"] or pending["render"]):
                err("修饰符没有作用到任何 SQL 段（endloop 前缺少 SQL）", ln)
            flush()
            popped = stack.pop()
            if len(popped) >= 3 and popped[1] == "loop":
                popped[2].end_line = ln
            i += 1
            continue

        # SYNTAX §4.13：顶层 --@dep 声明——与 --@after 同族但不建 DAG 边。
        # 只做结构化并进入闸门清单（Job.deps / DagGraph.dep_gates），
        # 不吸附到紧随段、不写 pending，故与 --@after 跨文件形态明确区分。
        if name == "dep":
            if not rest:
                err("[E_DEP_EMPTY] @dep 需要依赖声明", ln)
            dep_decls.append({"raw": rest, "line": ln})
            i += 1
            continue

        # 遇到新注解先收尾上一段（修饰符只作用于紧随的 SQL 段）
        flush()

        # ---------------- 变量块 ----------------
        if name == "var":
            if stack:
                err("@var 只能出现在最外层", ln)
            if rest == "{":
                i += 1
            elif rest.startswith("{") and (rest.endswith("}") or rest.endswith("--}")):
                # 单行写法：@var { A <- 'x' ; B <- 'y' ; }  或  ... --}（v2）
                inner = rest[1:-3] if rest.endswith("--}") else rest[1:-1]
                for piece in inner.split(";"):
                    if piece.strip():
                        vd = _parse_var_line(piece.strip() + ";", ln, path)
                        if vd is not None:
                            var_defs.append(vd)
                i += 1
                continue
            elif rest == "":
                if i + 1 >= n or lines[i + 1].strip() != "{":
                    err("@var 后缺少 {", ln)
                i += 2
            else:
                # v2 对齐 vsql-mbt（scan.mbt 行式分支）：legacy `--@var <名> <值>`
                # （deprecated；mbt golden 327/105/110 在用）。值**原样**取余下
                # 全部文本（不脱引号，与 mbt `split_once_space` 一致）。
                _sp = rest.split(None, 1)
                if len(_sp) == 2 and re.match(r"^[A-Za-z_]\w*$", _sp[0]):
                    var_defs.append(VarDef(_sp[0], "str", _sp[1].strip(), ln))
                    i += 1
                    continue
                err("@var 语法错：%s" % rest, ln)

            closed = False
            while i < n:
                lr = lines[i].strip()
                li = i + 1
                if lr.startswith("}") or lr == "--}":
                    closed = True
                    i += 1
                    break
                if lr.endswith("--}"):
                    # `A <- 'x' --}`：同一行的变量定义 + v2 终结符
                    piece = lr[:-3].strip()
                    if piece:
                        vd = _parse_var_line(piece + ";", li, path)
                        if vd is not None:
                            var_defs.append(vd)
                    closed = True
                    i += 1
                    break
                if lr == "":
                    i += 1
                    continue
                if lr.startswith("@") or lr.startswith("--"):
                    inner = _ann(lr)
                    if inner and (inner[0] == "run" or inner[0].startswith("run_")):
                        # v2 家族：@run / @run_pg / @run_sqlite|mysql|oracle|spark
                        vd = _parse_var_line(lr, li, path)
                        var_defs.append(vd)
                    elif inner:
                        raise Unsupported(
                            "%s:%d  @var 内不支持 @%s" % (path, li, inner[0]))
                    i += 1
                    continue
                vd = _parse_var_line(lr, li, path)
                if vd is not None:
                    var_defs.append(vd)
                i += 1
            if not closed:
                err("@var 块未闭合", ln)
            continue

        # ---------------- 循环块 ----------------
        if name == "loop":
            m = _LOOP.match(rest)
            if not m:
                err("@loop 语法错：@loop NAME(VAR[, 'sep']) "
                    "[parallel_work_id=\"...\"] {", ln)
            lname = m.group(1) or ("loop%d" % (len(stack) + 1))
            lvar = m.group(2)
            sep = m.group(3) or ","
            tail = (m.group(4) or "").strip()
            # 行尾 KV 选项：目前仅支持 parallel_work_id（白名单），其余报错
            opts = {}
            for kv in _LOOP_KV.finditer(tail):
                opts[kv.group(1).lower()] = kv.group(2)
            unknown = set(opts) - set(["parallel_work_id"])
            if unknown:
                err("@loop 不支持参数：%s" % ", ".join(sorted(unknown)), ln)
            # 去掉已识别 KV 后，残余（允许一个尾随 `{`）必须为空——否则是未知参数
            # 或**漏引号**的 KV（如 parallel_work_id=w1）：早先因行尾带 `{` 被跳过，
            # 导致参数被静默丢弃（漏引号的 pwid → 循环意外并行）。现一律报错。
            bare = _LOOP_KV.sub("", tail).strip()
            if bare.endswith("{"):
                bare = bare[:-1].rstrip()
            if bare:
                err("@loop 行尾无法识别：%s" % bare, ln)
            if tail.endswith("{"):
                i += 1
            else:
                if i + 1 >= n or lines[i + 1].strip() != "{":
                    err("@loop 后缺少 {", ln)
                i += 2
            node = LoopNode(lname, lvar, sep, ln,
                            parallel_work_id=opts.get("parallel_work_id"))
            for (_, k, _o) in stack:
                if k == "loop":
                    raise Unsupported("%s:%d  嵌套 @loop 不支持（P1）" % (path, ln))
            if node.parallel_work_id is not None and stack:
                raise Unsupported(
                    "%s:%d  parallel_work_id 只能写在最外层 @loop" % (path, ln))
            cur_container().append(node)
            stack.append((node.body, "loop", node))
            continue

        # ---------------- 语句块（v2：@block NAME { ... --}） ----------------
        if name == "block":
            m = re.match(r"^([A-Za-z_]\w*)\s*(.*)$", rest)
            if not m:
                err("@block 需要块名：@block NAME { ... --}", ln)
            bname = m.group(1)
            tail = (m.group(2) or "").strip()
            if tail.endswith("--}"):
                # 内联：@block NAME { stmt; stmt --}
                inner = tail[:-3].rstrip()
                if inner.startswith("{"):
                    inner = inner[1:].strip()
                pending["name"] = bname
                pending["block"] = True
                if inner:
                    if not buf:
                        buf_line = ln
                    buf.append(inner)
                flush()
                i += 1
                continue
            if tail != "{":
                err("@block 行尾必须是 {（或内联 `... --}`）：@block NAME {", ln)
            for (_, k, _o) in stack:
                if k == "block":
                    err("@block 不支持嵌套", ln)
                if k == "loop":
                    raise Unsupported(
                        "%s:%d  @block 不能出现在 @loop 体内" % (path, ln))
            pending["name"] = bname
            pending["block"] = True
            # 借用 stack 做块跟踪，但容器仍取当前列表：@block 只产出一个段
            stack.append((cur_container(), "block", _BlockMark(bname, ln)))
            i += 1
            continue

        # ---------------- 修饰符 ----------------
        if name == "sql":
            if not _NAME.match(rest):
                err("@sql 需要合法名字：%s" % rest, ln)
            pending["name"] = rest
            i += 1
            continue

        if name == "after":
            deps = _parse_after(rest, ln, path)
            cur = pending["after"] or []
            have = set((d["file"], tuple(d["segs"])) for d in cur)
            for d in deps:
                key = (d["file"], tuple(d["segs"]))
                if key not in have:
                    have.add(key)
                    cur.append(d)
            pending["after"] = cur
            i += 1
            continue

        # v2 段修饰（对齐 vsql-mbt / PLAN_SYNC_SINK_TRANSFORM_DIALECT）：
        # @transform 可链式多次；@sink 多出口；@dialect 段内重复视为错误。
        if name == "transform":
            spec = _parse_transform_spec(rest, ln, path)
            pending["transforms"] = (pending["transforms"] or []) + [spec]
            i += 1
            continue

        if name == "sink":
            spec = _parse_sink_spec(rest, ln, path)
            pending["sinks"] = (pending["sinks"] or []) + [spec]
            i += 1
            continue

        if name == "dialect":
            d = _parse_dialect_spec(rest, ln, path)
            if pending["dialect"] is not None:
                err("[E_DIALECT_SYNTAX] 段内 --@dialect 重复（后写覆盖视为错误）", ln)
            pending["dialect"] = d
            i += 1
            continue

        # 对齐 Clip 2026-12-15：段级渲染闸声明 auto | none | vars=a,b。
        if name == "render":
            rd = rest.strip()
            low = rd.lower()
            if low == "auto":
                rd = "auto"
            elif low == "none":
                rd = "none"
            elif re.match(r"(?is)^vars\s*=\s*[A-Za-z_][\w]*(?:\s*,\s*[A-Za-z_]\w*)*$", rd):
                rd = "vars=" + ",".join(
                    x.strip() for x in rd.split("=", 1)[1].split(","))
            else:
                err("E_RENDER_SYNTAX --@render 只支持 auto | none | vars=a,b：%s" % rest, ln)
            if pending["render"] is not None:
                err("E_RENDER_SYNTAX 同一段重复 --@render", ln)
            pending["render"] = rd
            i += 1
            continue

        # SYNTAX §4.6：`--@include <path>` 片段内联；不兼任段名，未知注解透传
        # 的既有分支不受影响（include 是已知注解，在此结构化）。
        if name == "include":
            if not rest:
                err("[E_INCLUDE_EMPTY] @include 需要片段路径", ln)
            p = _unquote(rest)
            if p is None:
                if rest.startswith(("'", '"')):
                    err("[E_INCLUDE_EMPTY] @include 路径引号不闭合", ln)
                p = rest.strip()
            if not p:
                err("[E_INCLUDE_EMPTY] @include 需要片段路径", ln)
            pending["includes"] = (pending["includes"] or []) + [p]
            i += 1
            continue

        if name == "save":
            # SYNTAX §4.7：dir:'目录' / '完整路径.sql' / 裸路径兼容形态；
            # 堆叠合法（一段多条），单条永远只产一个文件。
            if not rest:
                err("[E_SAVE_EMPTY] @save 需要路径", ln)
            m = re.match(r"^dir\s*:\s*(.*)$", rest)
            if m:
                d = _unquote(m.group(1))
                if d is None:
                    err("[E_SAVE_SYNTAX] dir: 后必须是引号目录：dir:'目录'", ln)
                if not d.strip():
                    err("[E_SAVE_EMPTY] @save dir: 目录不能为空", ln)
                item = ("dir", d)
            else:
                p = _unquote(rest)
                if p is None:
                    if rest.startswith(("'", '"')):
                        err("[E_SAVE_SYNTAX] @save 路径引号不闭合", ln)
                    p = rest.strip()
                if not p:
                    err("[E_SAVE_EMPTY] @save 需要路径", ln)
                if not (p.lower().endswith(".sql") or "/" in p or "\\" in p):
                    err("[E_SAVE_SYNTAX] @save 需要 'xxx.sql' 或 dir:'目录' 形态", ln)
                item = ("file", p)
            pending["saves"] = (pending["saves"] or []) + [item]
            i += 1
            continue

        if name in ("run", "run_pg"):
            err("@%s 只能写在 @var 块里" % name, ln)

        if name == "check":
            pending["check"] = _parse_check(rest, path, ln)
            i += 1
            continue

        # 别名注解（对齐 Clip 2026-11-28）：--@depgate / --@resgate
        if name == "depgate":
            pending["check"] = _parse_check("dep " + rest, path, ln)
            i += 1
            continue
        if name == "resgate":
            pending["check"] = _parse_check("result " + rest, path, ln)
            i += 1
            continue

        # v2 对齐 vsql-mbt（`scan.mbt` 兜底 `Raw`）：未知 `--@x`（含历史 `--@etl`）
        # 一律**原样透传**——并入当前段正文，渲染 SQL 与之逐字节一致。解析不得因
        # 未知注解失败（否则同一份模板在 mbt 能出 DAG、在本仓不能，破坏三方一致）。
        # 笔误防呆改由静态 lint 的 `W_UNKNOWN_ANNOTATION` 承担（见 lint.py）。
        if not buf:
            buf_line = ln
        buf.append(raw)
        i += 1
        continue

    if not has_sql(buf) and (
            pending["check"] or pending["name"] or pending["saves"]
            or pending["includes"] or pending["transforms"]
            or pending["sinks"] or pending["dialect"] or pending["render"]):
        raise ParseError("%s:%d  文件结尾的修饰符没有作用到任何 SQL 段" % (path, n))
    flush()
    if stack:
        kind, obj = stack[-1][1], stack[-1][2]
        raise ParseError("%s:%d  %s 块未闭合" % (path, obj.line, "@" + kind))

    job = Job(path, base_dir, var_defs, root, deps=dep_decls)
    job.source = text           # 模板原文：parallel 批次键 run_key 用（对齐 Clip）
    job.validate()
    return job


def _parse_var_line(s, ln, path):
    raw = s.strip()
    if raw.startswith("--"):
        raw = raw[2:].lstrip()
    pg = False
    is_run = False
    run_dialect = ""           # v2：@run 家族方言（"" = 配置默认；pg 保留兼容）
    if raw.startswith("@run"):
        after_run = raw[4:].lstrip()
        if after_run.startswith("_"):
            # v2 家族：@run_sqlite / @run_pg / @run_mysql / @run_oracle / @run_spark
            mtok = re.match(r"^_([A-Za-z_]\w*)", after_run)
            suf = mtok.group(1).lower() if mtok else ""
            # SYNTAX §1：归一后再校验硬白名单（sparksql→spark、
            # postgres|postgresql→pg），与 --@dialect 共用同一注册表。
            raw_suf = suf
            suf = normalize_dialect(suf)
            if suf not in _DIALECTS:
                raise ParseError(
                    "%s:%d  [E_RUN_DIALECT] @run_ 后缀不是已知方言"
                    "（sqlite|pg|mysql|oracle|spark）：_%s" % (path, ln, raw_suf))
            run_dialect = suf
            pg = (suf == "pg")
            is_run = True
            raw = after_run[len(raw_suf) + 1:].strip()
        else:
            # 裸 @run：走配置 dialects 默认方言（本仓无配置，执行期由调用方决定）
            is_run = True
            raw = after_run.strip()
    # v2 对齐（vsql-mbt）：行尾 `;` 可带可不带（现网两者皆有，放宽兼容）。
    if raw.endswith(";"):
        raw = raw[:-1].strip()
    body = raw.strip()
    if not body:
        raise ParseError("%s:%d  变量定义不能为空：%s" % (path, ln, s))
    m = _VAR_DEF.match(body)
    if not m:
        raise ParseError("%s:%d  变量定义语法错：%s" % (path, ln, s))
    name, op, raw_val = m.group(1), m.group(2), m.group(3).strip()

    # SYNTAX §4.1 canonical：`@run` 家族置于**条目右值**、无括号——
    #   NAME <- @run 'sql' / NAME <- @run_pg 'sql' / NAME <- @run_pg <~ 'f.sql'
    # 旧独立行 `--@run NAME <- …` 为兼容形态（见函数头）。未知后缀 → E_RUN_DIALECT。
    if op == "<-" and raw_val.startswith("@run"):
        after = raw_val[4:].lstrip()
        if after.startswith("_"):
            mtok = re.match(r"^_([A-Za-z_]\w*)", after)
            raw_suf = mtok.group(1).lower() if mtok else ""
            suf = normalize_dialect(raw_suf)
            if suf not in _DIALECTS:
                raise ParseError(
                    "%s:%d  [E_RUN_DIALECT] @run_ 后缀不是已知方言"
                    "（sqlite|pg|mysql|oracle|spark）：_%s" % (path, ln, raw_suf))
            after = after[len(raw_suf) + 1:].strip()
            run_dialect = suf
            pg = (suf == "pg")
        is_run = True
        if after.startswith("<~"):
            op = "<~"
            raw_val = after[2:].strip()
        else:
            raw_val = after

    if op == "<~" and raw_val.startswith("@run"):
        # v2 对齐 vsql-mbt：`NAME <~ @run_pg 'f.sql'`（文件形态 + 入口方言后缀，
        # 与 canonical `NAME <- @run_pg <~ 'f.sql'` 等价）——322 金样实证。
        after = raw_val[4:].lstrip()
        if after.startswith("_"):
            mtok = re.match(r"^_([A-Za-z_]\w*)", after)
            raw_suf = mtok.group(1).lower() if mtok else ""
            suf = normalize_dialect(raw_suf)
            if suf not in _DIALECTS:
                raise ParseError(
                    "%s:%d  [E_RUN_DIALECT] @run_ 后缀不是已知方言"
                    "（sqlite|pg|mysql|oracle|spark）：_%s" % (path, ln, raw_suf))
            after = after[len(raw_suf) + 1:].strip()
            run_dialect = suf
            pg = (suf == "pg")
        is_run = True
        raw_val = after.strip()

    if op == "<~":
        val = raw_val.strip()
        if not val.startswith("'"):
            raise ParseError("%s:%d  <~ 后必须是单引号路径" % (path, ln))
        # 找路径的闭合单引号（支持反斜杠转义）
        i, n = 1, len(val)
        while i < n:
            if val[i] == "\\":
                i += 2
                continue
            if val[i] == "'":
                break
            i += 1
        if i >= n:
            raise ParseError("%s:%d  <~ 路径缺少闭合单引号" % (path, ln))
        p = _unquote(val[:i + 1])
        rest = val[i + 1:].strip()
        mapping = {}
        # 映射：KEY="替换文本"；KEY 可以是标识符（替换 {KEY}/${KEY}），
        # 也可以是带引号的字面 token（如 '{start_ds}'，整段替换，用于占位符本身带引号的场景）
        while rest:
            m2 = re.match(
                r"('(?:[^'\\]|\\.)*'|[^\s=\"']+)\s*=\s*(\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')",
                rest)
            if not m2:
                raise ParseError(
                    "%s:%d  <~ 之后的映射必须是 KEY=\"...\"（KEY 可为标识符或带引号 token）：%s"
                    % (path, ln, rest))
            key = m2.group(1)
            sv = m2.group(2)[1:-1]
            sv = sv.replace('\\"', '"').replace("\\'", "'").replace("\\\\", "\\")
            mapping[key] = sv
            rest = rest[m2.end():].strip()
        return VarDef(name, "run_file" if is_run else "file", p, ln, pg=pg,
                      mapping=mapping, dialect=run_dialect,
                      run_form=("file" if is_run else ""))

    p = _unquote(raw_val)
    if is_run:
        if p is not None:
            return VarDef(name, "run", p, ln, pg=pg, dialect=run_dialect,
                          run_form="sql")
        return VarDef(name, "run", raw_val, ln, pg=pg, expr=True,
                      dialect=run_dialect, run_form="sql")
    if p is not None:
        return VarDef(name, "str", p, ln)
    return VarDef(name, "expr", raw_val, ln)


# v0 检查站运算符（对齐 vsql-mbt emit/plan.mbt::is_check_op）。
_CHECK_OPS = (">", ">=", "<", "<=", "==", "!=", "=",
              "in", "exists", "contains")


def _legacy_triplet(s):
    """从 v0 `<target> <op> <expected>` 语法里还原三元组。

    对齐 vsql-mbt emit/plan.mbt::legacy_triplet：从第 2 个 token 起找第一个
    运算符，其前为 target、本身为 op、其后为 expected（各按空格重连）。
    找不到运算符时返回三个空串。
    """
    parts = s.split()
    op_pos = -1
    for i in range(1, len(parts)):
        if parts[i] in _CHECK_OPS:
            op_pos = i
            break
    if op_pos < 1:
        return ("", "", "")
    return (" ".join(parts[:op_pos]), parts[op_pos],
            " ".join(parts[op_pos + 1:]))


def _parse_check(rest, path, ln):
    """@check / @depgate / @resgate 的选项解析。

    两种检查，分开命名：
      depgate（依赖闸门，默认）：自动从本段 SQL 提取依赖表 → tb_meta 探针
          （先读当日缓存，未命中/落后才探测落盘）→ 未到达则拦。
          --@check / --@depgate [need=YYYYMMDD] [wait(interval=,timeout=)] [skip]
      resgate（结果核验）：本段产出 DataFrame 时核验行数（默认非空）。
          --@resgate / --@check result [min=N] [max=N] [expect=>0] [skip]
      assert（只读断言）：SQL 自身是单行单列断言，不执行业务。
          --@check assert [expect=>0] [meta]
      tb（单表规则）：--@check rule=KEY / --@check tb=db.tb [part=latest]
          [metric=count] [col=..] [op=>=] [thr=..]
      legacy（v0 弃用）：--@check <target> <op> <expected>（如 `rows_loaded > 0`）。
          对齐 vsql-mbt core/check_parse.mbt §1：mode 头不是已知模式、且不是
          k=v / skip / wait 时判定为 legacy，整段透传；运行时不做闸门，
          由静态 lint 报 `W_CHECK_LEGACY`。
    """
    o = {"mode": "meta", "skip": False, "need": None, "expect": None,
         "meta": False, "wait": None, "min": None, "max": None,
         "result": None}
    s = (rest or "").strip()
    _head = s.split()[0].lower() if s.split() else ""
    if _head in ("result", "resgate", "res"):
        o["mode"] = "result"
        s = s[len(_head):].strip()
    elif _head in ("dep", "depgate"):
        o["mode"] = "meta"
        s = s[len(_head):].strip()
    elif s.startswith("assert"):
        o["mode"] = "assert"
        s = s[6:].strip()
    else:
        # v0 legacy `<target> <op> <expected>`（弃用）。排除结构化写法：
        # k=v（含 `=`）、裸 `skip`、`wait(...)` 一律按选项继续解析（等价 mbt
        # 的「无 mode 头的 depgate」）。空 spec 也走选项解析（mode 保持 meta）。
        first = s.split()[0] if s.split() else ""
        is_option = ("=" in first) or (first == "skip") or first.startswith("wait")
        if s and not is_option:
            o["mode"] = "legacy"
            o["target"], o["op"], o["expected"] = _legacy_triplet(s)
            return o
    m = re.match(r"^wait\s*\(([^)]*)\)", s)
    if m:
        w = {}
        for kv in m.group(1).split(","):
            if "=" in kv:
                k, v = kv.split("=", 1)
                w[k.strip()] = v.strip()
        o["wait"] = w
        s = s[m.end():].strip()
    for tok in s.split():
        if tok == "skip":
            o["skip"] = True
        elif "=" in tok:
            k, v = tok.split("=", 1)
            k, v = k.strip(), v.strip()
            if k == "meta":
                o["meta"] = v.lower() not in ("0", "false", "no")
            elif k == "expect":
                o["expect"] = v
            elif k == "need":
                o["need"] = v
            elif k in ("min", "max"):
                if not v.isdigit():
                    raise ParseError("%s:%d  @check %s 需要整数：%s" % (path, ln, k, v))
                o[k] = int(v)
            elif k == "result":
                o["result"] = v.lower() not in ("0", "false", "no", "off", "skip")
            elif k in ("rule", "tb", "table", "part", "fixed", "metric",
                       "col", "op", "thr"):
                # `table=` 与 `tb=` 同义：归一到 tb，否则下游（_tb_check /
                # check_inline）只读 tb，table= 会静默走成 depgate 分支。
                o["tb" if k == "table" else k] = v
            else:
                raise ParseError("%s:%d  @check 不认识的参数：%s" % (path, ln, tok))
        elif tok:
            raise ParseError("%s:%d  @check 参数无法识别：%s" % (path, ln, tok))
    if o.get("rule") or o.get("tb"):
        if o["mode"] in ("assert", "result"):
            raise ParseError("%s:%d  rule/tb 与 assert/result 不能同时用" % (path, ln))
        if o["wait"]:
            raise ParseError("%s:%d  rule/tb 模式不支持 wait" % (path, ln))
        o["mode"] = "tb"
    if o["skip"] and (o["mode"] in ("assert", "result") or o["expect"]):
        raise ParseError("%s:%d  @check skip 不能和 assert/result/expect 同时用" % (path, ln))
    if o["mode"] in ("assert", "result") and o["wait"]:
        raise ParseError("%s:%d  %s 不支持 wait" % (path, ln, o["mode"]))
    return o


# ---------------------------------------------------------------- Job

class Job(object):
    def __init__(self, path, base_dir, var_defs, nodes, deps=None):
        self.path = path
        self.base_dir = base_dir
        self.var_defs = var_defs
        self.nodes = nodes
        # SYNTAX §4.13：顶层 --@dep 声明（{"raw", "line"}），只进闸门清单不建边。
        # 注意：不可命名 deps——Job.deps() 是既有的表依赖分析方法（零回归红线）。
        self.dep_decls = list(deps or [])
        self.source = ""        # 模板原文（run_key 用；compile_text 会回填）
        # SYNTAX §7：新扁平契约产出 `template`、旧 v1 产出 `source`；二者是
        # 同一模板原文。plan_to_job 双轨回填 source，template 属性取其实，
        # 使 run_key 对新旧 plan 一致（裁决 B 下游适配）。
        # <~ 文件变量：延迟到段渲染时再注入（循环变量可见）。
        # 编译期即可从 var_defs 推导：外部传 ctx（parallel.run_parallel）时不会
        # 调 eval_vars，若只在 eval_vars 里填，_lazy 会保持空集导致占位符残留。
        self._lazy = set(v.name for v in var_defs if v.kind == "file")

    @property
    def template(self):
        """模板原文（SYNTAX §7 `template`）。与 `source` 同源，供下游读取。"""
        return self.source

    @template.setter
    def template(self, value):
        self.source = value

    # ---------- 编译期校验 ----------

    def validate(self):
        names = {}
        for v in self.var_defs:
            if v.name in names:
                raise ParseError("%s:%d  变量重复定义：%s" % (self.path, v.line, v.name))
            names[v.name] = v

        sql_names = []
        for seg, _vals in self._iterate_static():
            if seg.name:
                if seg.name in sql_names:
                    raise ParseError("%s:%d  @sql 名字重复：%s"
                                     % (self.path, seg.line, seg.name))
                sql_names.append(seg.name)
            # SYNTAX §4.7：堆叠逐条校验——每条 file save 都必须含循环变量。
            for mode, target in (seg.saves or ([seg.save] if seg.save else [])):
                if mode == "file" and seg.loops:
                    if not any(("${%s}" % lv) in target or ("{%s}" % lv) in target
                               or ("$" + lv) in target for _ln, lv in seg.loops):
                        raise ParseError(
                            "%s:%d  @loop 内的 @save 文件路径必须含循环变量（如 ${%s}），否则会互相覆盖"
                            % (self.path, seg.line, seg.loops[0][1]))
        return True

    def _iterate_static(self):
        """不依赖变量值的遍历（只用于名字/落盘校验）。"""
        out = []

        def walk(nodes, loops):
            for n in nodes:
                if isinstance(n, Segment):
                    out.append((n, loops))
                else:
                    walk(n.body, loops + [n.var])
        walk(self.nodes, [])
        return out

    # ---------- 变量求值 ----------

    def eval_vars(self, rt, external=None):
        ctx = CTX()
        # SYNTAX §3：base_ctx 显式建模，只供 bind 期求值；渲染只认 flow_ctx。
        ctx.base = rt.base_ctx()
        self._lazy = set()
        external = external or {}
        for ext_name, ext_value in external.items():
            ctx.put(ext_name, ext_value)
        override_names = set(external)
        for v in self.var_defs:
            if v.name in override_names:
                continue
            if v.kind == "str":
                ctx.put(v.name, v.value)
            elif v.kind in ("file", "run_file"):
                p = v.value
                if not os.path.isabs(p):
                    p = os.path.join(self.base_dir, p)
                if not os.path.isfile(p):
                    raise VsqlError("%s:%d  <~ 文件不存在：%s" % (self.path, v.line, p))
                with open(p, "r", encoding="utf-8") as f:
                    content = f.read()
                # 占位符映射：标识符 KEY 换 {KEY}/${KEY}；带引号 token 整段替换
                for k, rep in (v.mapping or {}).items():
                    if re.match(r"^[A-Za-z_]\w*$", k):
                        content = content.replace("${%s}" % k, rep)
                        content = content.replace("{%s}" % k, rep)
                    else:
                        content = content.replace(k, rep)
                if v.kind == "run_file":
                    # 执行型必须现在就有确定 SQL：立即渲染
                    try:
                        content = rt.render(content, ctx)
                    except KeyError as e:
                        names = str(e).strip("'").split(";")
                        raise VsqlError(
                            "%s:%d  <~ 文件引用了未定义变量：%s（文件 %s）"
                            % (self.path, v.line, ", ".join(names), p))
                    self._bind_run(rt, ctx, v, content)
                else:
                    # 普通文件变量：原样存，段渲染时注入正文，再统一 render 一次
                    ctx.put(v.name, content)
                    self._lazy.add(v.name)
            elif v.kind == "run":
                sql = rt.eval_expr(v.value, ctx) if v.expr else v.value
                self._bind_run(rt, ctx, v, sql)
            else:
                # SYNTAX §3.2 引用绑定：右值先查 flow_ctx、再查 base_ctx；
                # 命中即写入 flow_ctx，本次渲染生效（显式结构，非隐式 namespace 兜底）。
                mref = re.match(r"^\s*([A-Za-z_]\w*)\s*$", v.value or "")
                bound = False
                if mref:
                    key = mref.group(1)
                    if key in ctx:
                        ctx.put(v.name, ctx[key])
                        bound = True
                    elif (ctx.base or {}).get(key) is not None:
                        ctx.put(v.name, ctx.base[key])
                        bound = True
                if bound:
                    continue
                try:
                    ctx.put(v.name, rt.eval_expr(v.value, ctx))
                except Exception as e:
                    hint = ""
                    if "not callable" in str(e):
                        hint = "（vools API 在当前环境不可用，请在 p3 运行）"
                    raise VsqlError("%s:%d  表达式求值失败（%s）%s：%s"
                                    % (self.path, v.line, e, hint, v.value))
        return ctx

    def _bind_run(self, rt, ctx, v, sql):
        tag = "@run_pg" if v.pg else "@run"
        try:
            val = rt.query_values(sql, vpg=v.pg)
        except (RunRejected, RunShapeError) as e:
            raise VsqlError("%s:%d  %s 失败：%s" % (self.path, v.line, tag, e))
        except Exception as e:
            raise VsqlError("%s:%d  %s 执行失败：%s: %s"
                            % (self.path, v.line, tag, type(e).__name__, str(e)[:200]))
        ctx.put(v.name, val)

    # ---------- 展开 ----------

    def iterate(self, ctx):
        out = []

        def walk(nodes, vals):
            for n in nodes:
                if isinstance(n, Segment):
                    out.append((n, dict(vals)))
                else:
                    raw = ctx.get(n.var, "")
                    parts = [p.strip() for p in str(raw).split(n.sep)]
                    parts = [p for p in parts if p]
                    # 串行展开要防手滑（一次跑上千段）；并行模式每个迭代只是入队一条任务，
                    # 允许到 5000（按天回溯一年 ~366 也是正常量级）。
                    limit = 5000 if n.parallel_work_id is not None else 100
                    if len(parts) > limit:
                        raise VsqlError("%s:%d  @loop %s 展开 %d 次，超过 %d 上限"
                                        % (self.path, n.line, n.name, len(parts), limit))
                    for p in parts:
                        nv = dict(vals)
                        nv[n.var] = p
                        walk(n.body, nv)
        walk(self.nodes, {})
        return out

    def _do_render(self, rt, ctx, seg, vals, sites=None):
        c = ctx.child(vals)
        text = seg.text
        restore_literals = []
        if sites is not None:
            text, restore_literals = protect_render_literals(text, sites)
        # SYNTAX §4.6：render 期读入 --@include 片段并前置到段正文；
        # 变量替换与转义由下方统一 rt.render 完成（循环变量/文件变量同样可见）。
        if getattr(seg, "includes", None):
            head = [rt.resolve_fragment(p, self.base_dir) for p in seg.includes]
            if head:
                text = "\n".join(head) + "\n" + text
        # 文件变量延迟注入：先把文件内容替换进正文，再统一渲染，
        # 这样文件里的 ${VAR} 也能拿到 @loop 的当前迭代值（方案A）。
        if self._lazy:
            for name in self._lazy:
                if name not in c:
                    continue
                pat = re.compile(r"\$\{" + name + r"\}|\$" + name + r"\b")
                if pat.search(text):
                    text = pat.sub(lambda m, _v=c[name]: _v, text)
        # SYNTAX §3：vools 默认 lenient，未绑定引用原样透传；显式 strict_vars=True
        # 时对齐 Clip 走 strict。vools 的 D4 花括号语义要求单轮渲染，避免把
        # `{{aV}}` 在第二轮误当普通 `{{X}}` 反转义，故不照搬 Clip 的多轮循环。
        strict = bool(getattr(rt, "strict_vars", False))
        if strict:
            out = rt.render(text, c, mode="strict")
        else:
            out = rt.render(text, c)
        if restore_literals:
            for key, val in restore_literals:
                if out.count(key) != 1:
                    raise RenderGuardError(
                        "受保护字面量渲染后丢失：%s" % val)
            out = restore_render_literals(out, restore_literals)
        return out, c

    # ---------- 静态诊断（Clip 2026-12-21 lint_findings 兼容） ----------

    def lint_findings(self):
        """返回变量/日期诊断子集（不执行 @run、不连库；与 Clip 同形）。

        每项为 `(level, line, code, message)`；SQL 血缘/危险语句等更丰富规则
        仍由 `vools.sql.vsql.lint.lint()` 提供。
        """
        findings = []
        defined = set(v.name for v in self.var_defs)
        loop_vars = set()

        def walk(nodes):
            for n in nodes:
                if isinstance(n, LoopNode):
                    loop_vars.add(n.var)
                    walk(n.body)
                elif isinstance(n, Segment):
                    sites = render_sites(n.text) or {}
                    for site in (sites.get("refs") or []):
                        expr = (site.get("expr") or "").strip()
                        if not expr or expr in defined or expr in loop_vars:
                            continue
                        problem = Runtime.date_expr_problem(expr)
                        if problem:
                            findings.append((
                                "error", n.line, "E_DATE_EXPR",
                                "%s %s" % (expr, problem)))
                            continue
                        if Runtime._is_date_expr(expr):
                            base = Runtime.date_expr_base_name(expr)
                            if base == "run_date" and "run_date" not in defined:
                                findings.append((
                                    "warning", n.line, "W_DATE_WITHOUT_BIND",
                                    "run_date* expression without explicit "
                                    "`run_date <- run_date ;` binding; "
                                    "execution layer will reject"))
                            continue
                        if re.match(r"^[A-Za-z_]\w*$", expr):
                            findings.append((
                                "warning", n.line, "W_VAR_UNBOUND",
                                "variable `%s` is not bound by --@var "
                                "(passes through to executor)" % expr))
        walk(self.nodes)
        findings.sort(key=lambda x: (x[1], x[2], x[3]))
        return findings

    def _render_segment(self, rt, ctx, seg, vals, log, idx):
        """渲染前校验 --@render 声明并输出清单，渲染后执行字面量/残留闸。"""
        tag = seg.name or ("seg%d" % idx)
        sites = render_sites(seg.text)
        try:
            check_render_declaration(getattr(seg, "render_decl", None), sites)
        except RenderGuardError as e:
            raise VsqlError("%s  %s" % (tag, e))
        log(format_render_plan(sites, self.path, tag, seg.line))
        try:
            sql, c = self._do_render(rt, ctx, seg, vals, sites=sites)
            verify_rendered_sql(
                seg.text, sql, sites, strict=bool(getattr(rt, "strict_vars", False)),
                file_path=self.path, seg=tag, seg_line=seg.line)
        except RenderGuardError as e:
            raise VsqlError("%s 渲染闸失败：%s" % (tag, e))
        return sql, c

    # ---------- 输出 ----------

    def emit_sql(self, rt, ctx=None, header=True):
        ctx = ctx or self.eval_vars(rt)
        items = self.iterate(ctx)
        chunks = []
        for idx, (seg, vals) in enumerate(items, 1):
            sql, _c = self._render_segment(rt, ctx, seg, vals, rt.log, idx)
            # 纯 SQL（单段、无名字/修饰符/循环）不加头，保持零侵入
            show = header and (len(items) > 1 or seg.name or seg.check or
                               seg.save or vals)
            if show:
                tags = []
                if seg.check_mode == "assert":
                    tags.append("assert")
                elif seg.check:
                    tags.append("check")
                o = seg.check_opts or {}
                if o.get("skip"):
                    tags.append("skip")
                if o.get("wait"):
                    tags.append("wait")
                if o.get("need"):
                    tags.append("need=" + str(o["need"]))
                if o.get("expect"):
                    tags.append("expect=" + str(o["expect"]))
                if seg.save:
                    tags.append("save")
                loops = ", ".join(["%s=%s" % (k, v)
                                   for k, v in seg.loop_display(vals).items()])
                chunks.append("-- ===== %s (line %d%s) %s =====" % (
                    seg.name or ("seg%d" % idx), seg.line,
                    (", " + loops) if loops else "",
                    ("[" + ",".join(tags) + "]") if tags else ""))
            chunks.append(sql.strip())
            chunks.append("")
        return "\n".join(chunks).strip() + "\n"

    def emit_plan(self, rt, ctx=None):
        ctx = ctx or self.eval_vars(rt)
        lines = ["# vsql plan  src=%s" % self.path]
        for idx, (seg, vals) in enumerate(self.iterate(ctx), 1):
            sql, _c = self._render_segment(rt, ctx, seg, vals, rt.log, idx)
            tag = seg.name or ("seg%d" % idx)
            lines.append("[%d] name=%s line=%d loops=%s deps=%d%s%s" % (
                idx, tag, seg.line,
                ",".join(["%s=%s" % (k, v)
                          for k, v in seg.loop_display(vals).items()]) or "-",
                len(deps_of(sql)),
                ("  " + seg.check_mode) if seg.check_mode else "",
                ("  save:" + seg.save[0]) if seg.save else ""))
            lines.append("      " + format_render_plan(
                render_sites(seg.text), self.path, tag, seg.line))
            if getattr(seg, "dialect", None):
                lines.append("      dialect %s" % seg.dialect)
            for t in (getattr(seg, "transforms", None) or []):
                lines.append("      transform %s" % t)
            for s in (getattr(seg, "sinks", None) or []):
                lines.append("      sink %s" % s)
            for t in deps_of(sql):
                lines.append("      dep %s" % t)
        lines.append("vars: " + ", ".join(sorted(ctx.keys())))
        return "\n".join(lines) + "\n"

    def deps(self, rt, ctx=None):
        ctx = ctx or self.eval_vars(rt)
        seen, out = set(), []
        for idx, (seg, vals) in enumerate(self.iterate(ctx), 1):
            sql, _c = self._render_segment(rt, ctx, seg, vals, rt.log, idx)
            for t in deps_of(sql):
                low = t.lower()
                if low not in seen:
                    seen.add(low)
                    out.append(t)
        return out

    # ---------- 执行 ----------

    def _need_of(self, opts, rt):
        need = (opts or {}).get("need")
        if not need:
            return None
        if str(need).lower() == "run_date":
            return rt.run_date or None
        return str(need)

    def _meta_check(self, rt, tag, sql, opts, cache, log):
        """depgate（依赖闸门）：自动提取本段 SQL 的依赖表 → 探针判定。

        探针本身缓存优先（Runtime._depgate_one → tb_meta.probe）；
        无 tb_meta 时退回 get_modify_times，保证本地可单测。
        """
        tables = deps_of(sql)
        if not tables:
            log("[%s] depgate: 无依赖表，跳过" % tag)
            return
        need = self._need_of(opts, rt)
        wait = (opts or {}).get("wait")
        try:
            if wait:
                good, fails = rt.check_tables_wait(
                    tables, need=need,
                    interval=wait.get("interval", 120),
                    timeout=wait.get("timeout", 1800))
            else:
                good, fails = rt.check_tables(tables, need=need, cache=cache)
        except RuntimeError as e:
            raise VsqlError("%s  %s" % (tag, e))
        if not good:
            msg = ["%s  depgate 依赖表未就绪：%d/%d" % (tag, len(fails), len(tables))]
            for t, part, why in fails:
                msg.append("  x %s  %s  %s" % (t, part or "-", why))
            raise CheckFailed("\n".join(msg))
        log("[%s] depgate: %d/%d 张表已到达" % (tag, len(tables), len(tables)))

    def _tb_check(self, rt, tag, opts, log):
        """@check rule=... / @check tb=...：查 vic_tb_part_daily + 规则判定。"""
        rd = getattr(rt, "run_date", None)
        try:
            if opts.get("rule"):
                r = rt.check_rule(opts["rule"], rd)
            else:
                r = rt.check_inline(opts, rd)
        except Exception as e:
            raise VsqlError("%s  check 执行异常：%s" % (tag, e))
        if not r.get("ready"):
            raise CheckFailed("%s  依赖未就绪：%s" % (tag, r.get("reason")))
        log("[%s] check: %s" % (tag, r.get("reason") or "ok"))

    # ---------- 并行支持（对齐 Clip 真源 vsql.py:565-600） ----------

    def _res_check(self, rt, tag, res, opts, log):
        """resgate（结果核验）：结果是 DataFrame / 写入产物时核验行数。"""
        mn = opts.get("min")
        mx = opts.get("max")
        exp = opts.get("expect")
        info = rt.result_check(res, min_rows=mn, max_rows=mx, expect=exp)
        kind = info.get("kind")
        if kind == "none":
            log("[%s] resgate: 非 DataFrame，跳过" % tag)
            return
        if info.get("err"):
            log("[%s] resgate: %s（不阻断）" % (tag, info["err"]))
            return
        n = info.get("rows")
        if n is not None and not rt._row_ok(n, min_rows=mn, max_rows=mx, expect=exp):
            raise VsqlError("%s  resgate 未通过：rows=%s（min=%s max=%s expect=%s）"
                            % (tag, n, mn, mx, exp))
        if info.get("empty"):
            raise VsqlError("%s  resgate 结果为 0 行，已阻断写入/继续" % tag)
        log("[%s] resgate ok%s" % (
            tag, (" rows=%s" % n) if n is not None else "（非空）"))

    def parallel_loop(self):
        """返回声明了 parallel_work_id 的最外层 LoopNode；没有则 None（串行）。"""
        for n in self.nodes:
            if isinstance(n, LoopNode) and n.parallel_work_id is not None:
                return n
        return None

    def groups(self, ctx):
        """按「一次循环迭代」分组，供并行任务使用。

        返回 [(vals, [seg, ...]), ...]，保持出现顺序。
        一个任务 = 一次迭代内按原顺序执行的所有段，段间顺序不变。
        """
        grouped = []
        for seg, vals in self.iterate(ctx):
            key = tuple(sorted(vals.items()))
            if grouped and grouped[-1][0] == key:
                grouped[-1][1].append(seg)
            else:
                grouped.append((key, [seg], vals))
        return [(vals, segs) for (_k, segs, vals) in grouped]

    def run_key(self, ctx):
        """批次键 = 模板绝对路径 + 全文 + 所有变量取值。

        改模板或改变量（如 run_date / DSS）→ 新批次；重复启动同一批次 → 幂等复用。
        """
        import hashlib
        h = hashlib.sha1()
        # 模板原文：新 plan 契约 `template` / 旧 v1 `source` 同源（裁决 B）。
        for part in [os.path.abspath(self.path), self.template or ""]:
            h.update(part.encode("utf-8"))
            h.update(b"\x00")
        for k in sorted(ctx.keys()):
            h.update(("%s=%s" % (k, ctx[k])).encode("utf-8"))
            h.update(b"\x00")
        return h.hexdigest()

    # ---------- 执行 ----------

    def _exec_one(self, rt, ctx, seg, vals, check, dry_run, cache, log, idx, sink=None):
        """执行单个段。返回 (kind, 语句数)，kind ∈ ok / assert / skip。

        串行 run() 与并行任务共用本方法，保证两条路径语义一致
        （对齐 Clip 真源 vsql.py:726-776）。
        """
        tag = seg.name or ("seg%d" % idx)
        disp = seg.loop_display(vals)
        if disp:
            tag = "[%s] %s" % (", ".join(["%s=%s" % (k, v)
                                          for k, v in disp.items()]), tag)
        # SYNTAX §4.12：段声明的方言必须有已配置 runtime（fail-closed）。
        rt.require_dialect(getattr(seg, "dialect", None),
                           getattr(self, "dialects", None))
        sql, c = self._render_segment(rt, ctx, seg, vals, log, idx)
        opts = seg.check_opts or {}

        # ---- assert：这段 SQL 本身是断言，不执行业务 ----
        if seg.check_mode == "assert":
            try:
                val = rt.assert_value(sql, expect=opts.get("expect"))
            except AssertShapeError as e:
                raise VsqlError("%s  assert 结构不对：%s" % (tag, e))
            except AssertFailed as e:
                raise VsqlError("%s  assert 未通过：%s" % (tag, e))
            except RunRejected as e:
                raise VsqlError("%s  %s" % (tag, e))
            log("[%s] assert ok（值=%s）" % (tag, val))
            if opts.get("meta"):
                self._meta_check(rt, tag, sql, opts, cache, log)
            return ("assert", 0)

        # ---- 前置检查：depgate（默认）/ tb 规则 / resgate ----
        need_result = False
        if (seg.check or check) and not opts.get("skip"):
            if seg.check_mode == "legacy":
                # v0 legacy `<target> <op> <expected>`（弃用）：运行时不做闸门，
                # 由静态 lint 报 W_CHECK_LEGACY；保持执行路径零侵入。
                log("[%s] legacy @check（v0 弃用，跳过闸门）" % tag)
            elif seg.check_mode == "result":
                need_result = True          # 显式结果核验
            elif opts.get("rule") or opts.get("tb"):
                self._tb_check(rt, tag, opts, log)
            else:
                self._meta_check(rt, tag, sql, opts, cache, log)
                # 依赖闸门放行后顺带核验产出，默认开；result=off 可关。
                # 全局 check=True 的无注解段（seg.check=False）不做 result 检查。
                need_result = bool(seg.check and opts.get("result") is not False)

        # SYNTAX §4.7：逐条落盘——一段多条 save 产多个文件，单条只产一个。
        for mode, target in (seg.saves or ([seg.save] if seg.save else [])):
            tgt = rt.render(target, c) if ("$" in target or "{" in target) else target
            rt.save_sql(sql, tgt, seg.name, disp)

        if dry_run:
            log("[%s] dry-run，跳过执行" % tag)
            return ("skip", 0)

        row_expect = None
        if need_result:
            row_expect = {"min": opts.get("min"), "max": opts.get("max"),
                          "expect": opts.get("expect")}
        stmts = split_statements(sql)
        for k, st in enumerate(stmts, 1):
            res = rt.run_statement(st, row_expect=row_expect)
            if need_result:
                self._res_check(rt, tag, res, opts, log)
            if sink is not None:
                sink({"tag": tag, "seg": seg, "sql": st,
                      "idx": k, "total": len(stmts), "res": res})
        log("[%s] ok (%d 条)" % (tag, len(stmts)))
        return ("ok", len(stmts))

    def run(self, rt=None, check=False, dry_run=False, log=None, cache=None,
            sink=None, ctx=None):
        rt = rt or default_runtime(log=log)
        log = log or rt.log
        if ctx is None:
            ctx = self.eval_vars(rt)
        cache = {} if cache is None else cache
        ok_n = assert_n = skip_n = 0
        for idx, (seg, vals) in enumerate(self.iterate(ctx), 1):
            kind, _n = self._exec_one(rt, ctx, seg, vals, check, dry_run,
                                      cache, log, idx, sink=sink)
            if kind == "ok":
                ok_n += 1
            elif kind == "assert":
                assert_n += 1
            else:
                skip_n += 1
        return {"executed": ok_n, "asserted": assert_n, "dry_run": skip_n}


# ---------------------------------------------------------------- 入口

def compile_file(path):
    with open(path, "r", encoding="utf-8") as f:
        return compile_text(f.read(), path)


def _default_run_date():
    """缺省业务日期：本机昨天（T-1，%Y%m%d），跨月/跨年由 timedelta 处理。"""
    import datetime
    return (datetime.date.today()
            - datetime.timedelta(days=1)).strftime("%Y%m%d")


# run_vsql 的保留关键字；其余 **kwargs 一律视为模板变量。
_RUN_VSQL_RESERVED = ("log", "check", "cache", "sink", "path", "strict")


def _external_var_text(value):
    """把 run_vsql 的 Python 入参转换为模板 CTX 字符串。

    模板 @var/SQL 占位符统一消费字符串；get_months(...).sorted() 等调用可能
    传入 vicList/VList/list。此类序列按逗号拼接，避免下游继续调用 .split()
    时出现 ``vicList has no attribute split``。其他对象沿用 CTX.put 的 str()。
    """
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    is_sequence = isinstance(value, (list, tuple, set, frozenset))
    if not is_sequence and type(value).__name__ in ("vicList", "VList"):
        is_sequence = True
    if is_sequence:
        try:
            return ",".join("" if item is None else str(item) for item in value)
        except Exception:
            return str(value)
    return str(value)


def run_vsql(content_or_file, run_date=None, dry_run=False, **kwargs):
    """一站式编译 + 变量装配 + 渲染/执行 vsql（Clip 2026-12-21 对齐）。

    `dry_run=True` 返回 header=False 的纯 SQL 字符串，不执行业务段；
    `strict` 覆盖 Runtime.strict_vars（默认 True，与 Clip 一致；False 时
    未绑定变量/日期原样保留）；其余 kwargs 同时注入 default_runtime 的
    extra_ns 与段渲染 flow_ctx（如 scan_dss/out_dss/region）。
    """
    log = kwargs.pop("log", None)
    check = kwargs.pop("check", False)
    cache = kwargs.pop("cache", None)
    sink = kwargs.pop("sink", None)
    src_path = kwargs.pop("path", None)
    strict = kwargs.pop("strict", None)
    variables = kwargs

    if run_date is None:
        run_date = _default_run_date()

    if os.path.isfile(content_or_file):
        job = compile_file(content_or_file)
    else:
        job = compile_text(content_or_file, src_path or "<run_vsql>")

    raw_seed = dict(variables)
    raw_seed["run_date"] = run_date
    seed = {k: _external_var_text(v) for k, v in raw_seed.items()}

    rt = default_runtime(run_date=run_date, log=log,
                         extra_ns=dict(raw_seed) if raw_seed else None)
    if strict is None:
        # Clip 2026-12-21 run_vsql 默认执行层 strict；vools default_runtime()
        # 本身仍保持 strict_vars=False 以兼容既有库 API。
        rt.strict_vars = True
    else:
        rt.strict_vars = bool(strict)

    ctx = job.eval_vars(rt, external=seed)
    ctx = ctx.child(seed)

    if dry_run:
        return job.emit_sql(rt, ctx=ctx, header=False)
    return job.run(rt=rt, ctx=ctx, check=check, dry_run=False,
                   log=log, cache=cache, sink=sink)


def _build_rt(args):
    run_date = args.date or _default_run_date()
    return default_runtime(run_date=run_date,
                           log=lambda m: sys.stderr.write(m + "\n"))


def _static_ctx(job):
    """build 期可用的变量值：只取 str 字面量 @var（不执行 SQL）。"""
    return dict([(v.name, v.value) for v in job.var_defs if v.kind == "str"])


def _loop_literal_parts(vals, node, path_key="<loop>"):
    """返回可静态展开的循环取值；无法静态解析返回 None。"""
    raw = vals.get(node.var)
    if raw is None:
        return None
    parts = [p.strip() for p in str(raw).split(node.sep)]
    parts = [p for p in parts if p]
    if len(parts) > 5000:
        raise ParseError(
            "%s  E_LOOP_LIMIT @loop %s 迭代数 %d > 5000 上限"
            % (path_key, node.name, len(parts)))
    return parts


def main(argv=None):
    p = argparse.ArgumentParser(prog="vsql", description="SQL 注解薄层（P0）")
    p.add_argument("cmd", choices=["emit-sql", "emit-plan", "deps", "run",
                                   "ir", "dag", "dialects", "lint"])
    p.add_argument("file", nargs="*",
                   help="单文件命令取第一个；dag 可传多个文件（工程构建）；dialects 无需文件")
    p.add_argument("--date", default="", help="run_date，如 20261113（默认昨天 T-1）")
    p.add_argument("--check", action="store_true", help="对所有段开启元数据检查")
    p.add_argument("--dry-run", action="store_true", help="只渲染/检查，不执行")
    p.add_argument("--only", default="",
                   help="dag 子命令：逗号分隔的文件/节点子集（前驱上溯）")
    args = p.parse_args(argv)

    try:
        if args.cmd == "dialects":
            for d in available_dialects():
                src = "env/runtime" if d in ("spark", "pg", "sqlite") else "dialects: 配置"
                sys.stdout.write("%-10s %s\n" % (d, src))
            return 0
        if not args.file:
            p.error("命令 %s 需要 <file>" % args.cmd)
        job = compile_file(args.file[0])
        if args.cmd == "lint":
            findings = job.lint_findings()
            errors = 0
            for level, line, code, msg in findings:
                if level == "error":
                    errors += 1
                sys.stdout.write("%s:%d %s %s\n"
                                 % ("E" if level == "error" else "W", line, code, msg))
            return 1 if errors else 0
        rt = _build_rt(args)
        if args.cmd == "emit-sql":
            sys.stdout.write(job.emit_sql(rt))
        elif args.cmd == "emit-plan":
            sys.stdout.write(job.emit_plan(rt))
        elif args.cmd == "deps":
            for t in job.deps(rt):
                sys.stdout.write(t + "\n")
        elif args.cmd == "ir":
            ir = {"vars": [], "nodes": []}
            for v in job.var_defs:
                ir["vars"].append({
                    "name": v.name, "kind": v.kind, "value": v.value,
                    "line": v.line, "pg": v.pg, "expr": v.expr,
                    "dialect": getattr(v, "dialect", ""),
                    "mapping": v.mapping,
                })

            def _nd(n):
                if isinstance(n, LoopNode):
                    literal_parts = _loop_literal_parts(
                        _static_ctx(job), n, job.path)
                    mode = "static" if literal_parts and len(literal_parts) <= 100 \
                        else "dynamic"
                    return {
                        "kind": "loop", "line": n.line,
                        "end_line": getattr(n, "end_line", -1),
                        "name": n.name, "var": n.var, "sep": n.sep,
                        "mode": mode,
                        "parallel_work_id": n.parallel_work_id,
                        "after": getattr(n, "after", []),
                        "body": [_nd(x) for x in n.body],
                    }
                return {
                    "kind": "block" if getattr(n, "is_block", False) else "sql",
                    "line": n.line, "name": n.name,
                    "check": n.check_mode,
                    "check_opts": n.check_opts,
                    "save": list(n.save) if n.save else None,
                    "sinks": getattr(n, "sinks", []),
                    "transforms": getattr(n, "transforms", []),
                    "dialect": getattr(n, "dialect", None),
                    "after": getattr(n, "afters", []),
                    "dep_explicit": getattr(n, "deps_explicit", []),
                    "loops": n.loops, "text": n.text,
                }
            ir["nodes"] = [_nd(n) for n in job.nodes]
            sys.stdout.write(json.dumps(ir, ensure_ascii=False, indent=1,
                                        sort_keys=True) + "\n")
        elif args.cmd == "dag":
            files = list(args.file)
            if len(files) == 1 and os.path.isdir(files[0]):
                found = []
                for _dp, _dn, fns in os.walk(files[0]):
                    _dn[:] = [d for d in _dn if d not in ("__pycache__",)
                              and not d.startswith("_bak")]
                    for fn in sorted(fns):
                        if fn.endswith((".vsql", ".sql")):
                            found.append(os.path.join(_dp, fn))
                files = sorted(found)
            if not files:
                p.error("dag 未找到 .vsql/.sql 文件")
            base = files[0] if len(files) > 1 else os.path.dirname(
                os.path.abspath(files[0]))
            root_dir = os.path.dirname(os.path.abspath(base)) \
                if len(files) > 1 else base
            jobs = []
            for fp in files:
                key = os.path.relpath(os.path.abspath(fp), root_dir)
                jobs.append((key.replace("\\", "/"), compile_file(fp)))
            from .project import build_dag as _project_dag
            from .project import dag_to_dict, lift_dag
            graph = _project_dag(jobs)
            only = [x.strip() for x in args.only.split(",") if x.strip()]
            if only:
                graph_nodes = set(n.key for n in graph.nodes)
                expanded = []
                for x in only:
                    if x in graph_nodes:
                        expanded.append(x)
                    for n in graph.nodes:
                        if n.file == x and n.key not in expanded:
                            expanded.append(n.key)
                graph = lift_dag(graph, expanded)
            out = dag_to_dict(graph)
            out["loops"] = list(out.get("loop_groups") or [])
            sys.stdout.write(json.dumps(out, ensure_ascii=False, indent=1,
                                        sort_keys=True) + "\n")
        else:
            r = job.run(rt=rt, check=args.check, dry_run=args.dry_run)
            sys.stdout.write("done: %s\n" % r)
        return 0
    except VsqlError as e:
        sys.stderr.write("ERROR: %s\n" % e)
        return 2


if __name__ == "__main__":
    sys.exit(main())
