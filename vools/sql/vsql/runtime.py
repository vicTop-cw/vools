# -*- coding: utf-8 -*-
"""vools.sql.vsql.runtime — vsql DSL 的运行时（薄层）。

搬迁自 Clip 真源 D:/work/Clip/Jump/common/vsql_runtime.py
（2026-11-24 W2，计划 §3-W2；只读搬迁，行为对齐）。
2026-11-27 增量对齐真源 14:18 版：新增 _to_std_date / _day_add，
namespace 注入 run_date_std / day_add（@var 日期边界表达式）；
create table 分支补 `as [with...] select` 兼容与 Spark 2.x 动态分区
hive.exec.dynamic.partition(.mode) 两开关（含 old_vals 全量恢复）。

职责（只有这些）：
    ctx        变量上下文（全部 str）
    render     归一 $X/${X} -> {X}，再交给 formatEx 做最终替换
    run_sql    Spark 执行（vDF）
    check_meta 依赖表更新时间检查（get_modify_times 倒排取第一条）
    save_sql   SQL 文本落盘
    deps_of    从 SQL 文本抓依赖表（唯一集合）

约定：
    - Python 3.6 兼容（不用 f-string / 海象）
    - 显式不 import pyspark（含懒加载）；vDF 由 Runtime(vdf=...) 注入，
      未注入时 run_sql / run_statement 抛明确 RuntimeError
      （与真源唯一偏差：真源 create table 分支里有一处兜底
        `from pyspark.sql import SparkSession`，本版按 W2 约束移除，
        改抛 RunRejected 明确报错）
    - 所有外部能力都可通过 Runtime 构造参数替换（便于本地单测）

G5 回灌契约（emitter 幂等透传）：
    emit 后的 SQL 不得回灌 run_statement 重排，除非它以 WITH 开头——
    以 WITH 开头的语句视为已规整的幂等形态，run_statement 直接透传给 vDF。
    详见 emitter.py 模块 docstring 与 plan_schema.md。
"""
import os
import re

from .errors import VsqlError, MissingVar, DateUnbound, DateExprError

__all__ = [
    "Runtime", "default_runtime", "CTX",
    "strip_sql_noise", "deps_of", "writes_of", "split_statements",
    "split_cte_select",
    "guard_readonly",
    "RunRejected", "RunShapeError", "AssertShapeError", "AssertFailed",
]


class RunRejected(Exception):
    pass


class RunShapeError(Exception):
    pass


class AssertShapeError(Exception):
    pass


class AssertFailed(Exception):
    pass

# 变量引用：$X 或 ${X}；$$ 为转义
_REF = re.compile(r"\$(?:\{([A-Za-z_]\w*)\}|([A-Za-z_]\w*))")
_REF_BRACED = re.compile(r"\$\{([A-Za-z_]\w*)\}")

# 日期表达式族（SYNTAX §3.1）：run_date / run_day / run_week / run_month /
# run_days / run_weeks / run_months（含 _std / 偏移 / &w）
_DATE_FAMILY_R = re.compile(r"run_(?:date|day|week|month|days|weeks|months)\b")
_DATE_PH_R = re.compile(r"\$\{([^{}]+)\}|\{([^{}]+)\}")
_TMP_DOLLAR = "\x00DOLLAR\x00"

# 伪前缀（不是库名）
_PSEUDO = set(["http", "https", "file", "spark", "jdbc", "hdfs", "oss",
               "s3", "s3a", "ftp", "wasb", "abfs"])

# 表名：db.table（两段）
_TBL = re.compile(r"\b([A-Za-z_]\w*)\.([A-Za-z_]\w*)\b")

# from / join 后的别名
_FROM_JOIN = re.compile(
    r"\b(?:from|join)\s+([A-Za-z_][\w.]*)"
    r"(?:\s+(?:as\s+)?([A-Za-z_]\w*))?",
    re.I)

_ALIAS_STOP = set([
    "on", "where", "left", "right", "inner", "outer", "full", "cross",
    "join", "group", "order", "having", "limit", "union", "lateral",
    "tablesample", "distribute", "sort", "cluster", "window", "select",
])

_INSERT_TGT = re.compile(
    r"\binsert\s+(?:overwrite|into)\s+(?:table\s+)?([A-Za-z_][\w.]*)\b", re.I)
# create table [if not exists] T：输出表不应算依赖（新建表任务里依赖检查会误判）
_CREATE_TGT = re.compile(
    r"\bcreate\s+table\s+(?:if\s+not\s+exists\s+)?([A-Za-z_][\w.]*)\b", re.I)

# @var 表达式可用的 Python 内置（模板是内部可信文件，放开常用只读内置）
_SAFE_BUILTINS = {
    "len": len, "str": str, "int": int, "float": float, "bool": bool,
    "list": list, "dict": dict, "tuple": tuple, "set": set,
    "min": min, "max": max, "sum": sum, "sorted": sorted,
    "range": range, "abs": abs, "round": round, "enumerate": enumerate,
    "zip": zip, "any": any, "all": all, "reversed": reversed,
    "format": format, "repr": repr, "type": type, "isinstance": isinstance,
    "True": True, "False": False, "None": None,
}


class CTX(dict):
    """flow_ctx（值一律 str）；`.base` 存执行器注入的 base_ctx（SYNTAX §3）。

    base_ctx 只供 @var bind 期引用绑定/表达式求值使用，渲染器不消费、不校验。
    """

    def __init__(self, *args, **kwargs):
        self.base = kwargs.pop("base", None)
        dict.__init__(self, *args, **kwargs)

    def put(self, k, v):
        self[k] = "" if v is None else str(v)

    def child(self, extra):
        d = CTX(self, base=self.base)
        for k, v in extra.items():
            d.put(k, v)
        return d


def strip_sql_noise(sql):
    """去掉注释与字符串字面量（单遍扫描，避免 -- 在字符串里被误当注释）。

    反引号 `` ` `` **不是**字符串引号（MySQL 标识符引用）——原样保留，供
    `deps_of`/`writes_of` 剥壳后识别（对齐 vsql-mbt `deps.mbt::strip_backticks`）。
    """
    out = []
    i, n = 0, len(sql)
    while i < n:
        ch = sql[i]
        if ch == "-" and i + 1 < n and sql[i + 1] == "-":
            j = sql.find("\n", i)
            i = n if j < 0 else j
            out.append(" ")
            continue
        if ch == "/" and i + 1 < n and sql[i + 1] == "*":
            j = sql.find("*/", i + 2)
            i = n if j < 0 else j + 2
            out.append(" ")
            continue
        if ch in ("'", '"'):
            q = ch
            i += 1
            while i < n:
                if sql[i] == "\\":
                    i += 2
                    continue
                if sql[i] == q:
                    i += 1
                    break
                i += 1
            out.append("''")
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def deps_of(sql):
    """返回 SQL 的依赖表（db.table），去伪前缀、去别名列引用、去 insert 目标表，保序去重。

    **口径 = 全局 `db.table` 扫描**（对齐 Clip `common/vsql.py`，a2_1 Clip-parity 锁定）。
    与 vsql-mbt `analyze/deps.mbt`（**只取 FROM/JOIN 目标**）**不同**——二者是既有分歧，
    见 `docs/PLAN_vsql_align_mbt_v2_20261202.md §9-D9`；本仓不擅自改（会破 Clip parity）。
    """
    text = strip_sql_noise(sql or "").replace("`", "")
    aliases = set()
    for m in _FROM_JOIN.finditer(text):
        al = m.group(2)
        if al and al.lower() not in _ALIAS_STOP:
            aliases.add(al.lower())

    targets = set()
    for m in _INSERT_TGT.finditer(text):
        targets.add(m.group(1).lower())
    for m in _CREATE_TGT.finditer(text):
        targets.add(m.group(1).lower())

    seen = []
    mark = set()
    for m in _TBL.finditer(text):
        db, tb = m.group(1), m.group(2)
        full = db + "." + tb
        low = full.lower()
        if db.lower() in _PSEUDO:
            continue
        if db.lower() in aliases:          # a.col / b.col
            continue
        if low in targets:                 # insert 目标表
            continue
        if low not in mark:
            mark.add(low)
            seen.append(full)
    return seen


def writes_of(sql):
    """返回 SQL 的写入目标表（insert into/overwrite、create table），保序去重。

    与 deps_of 互补：deps_of 把写入目标从依赖里剔除，本函数专门取出它们，
    供静态 lint（E_ORDER_CONFLICT / W_UNCOVERED_DEP / E_SAVE_NO_WRITE）判定
    本地是否产出某张表。
    """
    text = strip_sql_noise(sql or "").replace("`", "")
    hits = []
    for m in _INSERT_TGT.finditer(text):
        hits.append((m.start(), m.group(1)))
    for m in _CREATE_TGT.finditer(text):
        hits.append((m.start(), m.group(1)))
    hits.sort(key=lambda x: x[0])
    seen = []
    mark = set()
    for _pos, t in hits:
        low = t.lower()
        if low not in mark:
            mark.add(low)
            seen.append(t)
    return seen


def _mask_escapes(text):
    """把 $$X / $${X} / $$ 和 `{{...}}` 掩成占位符，返回 (masked, store)；格式化后原样还原。

    - `$${X}` -> 字面量 `${X}`；`$$X` -> 字面量 `$X`；`$$` -> 一个字面 `$`
    - `{{X}}`（内容**无** `$`）-> 字面 `{X}`（成对才转义；无配对 `{{` / 孤立 `}}` 保持字面量）
    - `{{…$…}}`（内容**含** `$`）-> 花括号**保持字面** `{{…}}`，其内 `${X}` 由 render 照常替换
      （对齐 vsql-mbt `core/render.mbt::write_brace_escaped` 的按 `$` 切块语义：
      `{{a${dt}}}` -> `{{a<值>}}`）。

    成对语义对齐 mbt：该函数按 `$` 切块，只在**不含 `$` 的块**里做 `{{...}}` 反转义；
    含 `$` 的花括号保持字面。这里用「内容是否含 `$`」判定，等价。
    """
    store = {}

    def mask(m):
        key = "\x00E%d\x00" % len(store)
        store[key] = "$" + m.group(1)   # $$X -> 字面量 $X；$${X} -> 字面量 ${X}
        return key

    # $$ 后跟 ${X}/${<表达式>} / $X 时整体视为字面量（escape-wins，含日期表达式
    # `$${run_date-1}` → 字面 `${run_date-1}`）；单独 $$ 视为一个字面 $
    masked = re.sub(r"\$\$(\{[^{}]+\}|[A-Za-z_]\w*)", mask, text)
    masked = masked.replace("$$", "\x00DOLLAR\x00")

    # {{...}}：成对才转义；内容含 $ 时花括号保持字面（内部 ${X} 由 render 解析）。
    # 必须在 $ 处理之后（避免 $$ 掩码里的占位键被误当花括号内容）。
    def mask_brace(m):
        inner = m.group(1)
        key = "\x00B%d\x00" % len(store)
        store[key] = ("{{" + inner + "}}") if "$" in inner else ("{" + inner + "}")
        return key

    masked = re.sub(r"\{\{(.*?)\}\}", mask_brace, masked, flags=re.S)
    return masked, store


def split_statements(text):
    """按顶层 ; 切分（跳过字符串/注释里的 ;），去掉空段。"""
    out = []
    buf = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch in ("'", '"', "`"):
            q = ch
            buf.append(ch)
            i += 1
            while i < n:
                buf.append(text[i])
                if text[i] == "\\":
                    if i + 1 < n:
                        buf.append(text[i + 1])
                        i += 2
                        continue
                    i += 1
                    continue
                if text[i] == q:
                    i += 1
                    break
                i += 1
            continue
        if ch == "-" and i + 1 < n and text[i + 1] == "-":
            j = text.find("\n", i)
            if j < 0:
                buf.append(text[i:])
                i = n
            else:
                buf.append(text[i:j + 1])
                i = j + 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            j = text.find("*/", i + 2)
            if j < 0:
                buf.append(text[i:])
                i = n
            else:
                buf.append(text[i:j + 2])
                i = j + 2
            continue
        if ch == ";":
            seg = "".join(buf).strip()
            if seg:
                out.append(seg)
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        out.append(tail)
    return out


_WRITE_KW = re.compile(
    r"\b(insert|update|delete|merge|drop|truncate|alter|create|load|msck|"
    r"overwrite|grant|revoke|refresh)\b", re.I)


# ---------------- 自制 insert / create 语句 ----------------
# 支持：insert [into|overwrite] [table] T [partition(...)] with ... select ...
#       create table [if not exists] T partition(...) as|with ... select ...
#       （create 分支兼容 as 前缀；Spark 2.x 动态分区同步 hive.exec.* 三开关）
# Hive/Spark 的语法只允许 WITH 在最前面，这里把「前缀 + with ... select」重排成
# 「with ... 前缀 select ...」，或对 create 走 DataFrame 建表 + 动态分区写入。

_INSERT_HDR = re.compile(
    r"^(insert\s+(?:into|overwrite)\s+)"
    r"(?P<orcreate>or\s+create\s+table\s+)?"
    r"(?:table\s+)?"
    r"(?P<target>[A-Za-z_][\w.]*)\s*"
    r"(?P<part>partition\s*\([^)]*\))?\s*", re.I)

# 表返回语句头：show / describe / values / explain（Spark/Hive 方言常见）
# 这些不能作为普通 insert 尾部直接交给 vdf，必须先跑出 DataFrame 再写入
_TABLE_RETURN_HDR = re.compile(
    r"^(show|describe|desc|values|explain)\b", re.I)


def _has_static_part(part_text):
    """partition(...) 里是否含 `col=value` 静态分区项。"""
    if not part_text:
        return False
    body = re.match(r"(?is)^partition\s*\((.*)\)\s*$", part_text.strip())
    inner = body.group(1) if body else part_text
    for x in inner.split(","):
        if "=" in x:
            return True
    return False


def _parse_part_cols(part_text):
    """从 `partition(ds, dt=...)` 或裸 `ds, dt` 提取分区列名；静态分区抛错。"""
    pcols = []
    if not part_text:
        return pcols
    body = re.match(r"(?is)^partition\s*\((.*)\)\s*$", part_text.strip())
    inner = body.group(1) if body else part_text
    for x in inner.split(","):
        x = x.strip()
        if not x:
            continue
        nm = re.split(r"\s+", x, 1)[0]
        if "=" in nm:
            raise RunRejected("create table ... partition(...) 暂不支持静态分区：%s" % x)
        pcols.append(nm)
    return pcols

_CREATE_HDR = re.compile(
    r"^create\s+table\s+(if\s+not\s+exists\s+)?([A-Za-z_][\w.]*)\s*"
    r"partition\s*\(([^)]*)\)\s*", re.I)


def _skip_lead(s):
    """跳过开头的空白与注释。"""
    i, n = 0, len(s)
    while True:
        while i < n and s[i].isspace():
            i += 1
        if s.startswith("--", i):
            j = s.find("\n", i)
            i = n if j < 0 else j + 1
            continue
        if s.startswith("/*", i):
            j = s.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        return s[i:]


def split_cte_select(rest):
    """rest = 'with a as (...), b as (...) select ...'
    返回 (cte_part, select_part)；找不到顶层 select 时 select_part=''。"""
    depth, i, n = 0, 0, len(rest)
    quote = None
    while i < n:
        ch = rest[i]
        if quote:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            i += 1
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif depth == 0 and (ch.isalpha() or ch == "_"):
            j = i
            while j < n and (rest[j].isalnum() or rest[j] == "_"):
                j += 1
            if rest[i:j].lower() == "select":
                return rest[:i].rstrip(), rest[i:]
            i = j
            continue
        i += 1
    return rest, ""


def guard_readonly(sql, tag="@run"):
    """只读白名单：单语句 + select/with + 无写关键字。"""
    st = split_statements(sql)
    if len(st) != 1:
        raise RunRejected("%s 只允许一条语句（实际 %d 条）" % (tag, len(st)))
    s = st[0]
    m = re.match(r"(?is)^\s*([A-Za-z]+)", s)
    head = (m.group(1).lower() if m else "")
    if head not in ("select", "with"):
        raise RunRejected("%s 只允许 select/with，检测到：%s" % (tag, head or "?"))
    w = _WRITE_KW.search(strip_sql_noise(s))
    if w:
        raise RunRejected("%s 检测到写关键字：%s" % (tag, w.group(1)))
    return s


def _to_std_date(dt):
    """yyyyMMdd -> yyyy-MM-dd；其它格式原样返回。"""
    s = str(dt or "").strip()
    if len(s) == 8 and s.isdigit():
        return "%s-%s-%s" % (s[:4], s[4:6], s[6:8])
    return s


def _day_add(dt, n=0, fmt=None):
    """日期加减天数，返回与入参同格式的字符串（yyyyMMdd 或 yyyy-MM-dd）。

    @var 里算日期边界用，避免在 SQL 里写 cast(date_add(to_date(...))):
        NEXT_DAY <- day_add(run_date, 1) ;
    """
    import datetime
    s = str(dt or "").strip()
    f = "%Y-%m-%d" if "-" in s else "%Y%m%d"
    d = datetime.datetime.strptime(s[:10], f).date() + datetime.timedelta(days=int(n or 0))
    return d.strftime(fmt or f)


class Runtime(object):
    """把 vsql 需要的外部能力收在一处，全部可注入以便单测。"""

    # 裸表名（无库前缀）以这些前缀开头且走 @run 时自动切 vPg——对齐 Clip
    # vsql_runtime.py:654-663：查 vic_* 等 PG 表忘写 @run_pg 时，vDF 在 Hive
    # 里找不到同名表会挂住，自动识别避免阻塞。
    _PG_PREFIXES = ("vic_",)

    @classmethod
    def _looks_pg(cls, sql):
        """SQL 中 FROM/JOIN 后裸表名（无 '.'）以 PG 前缀开头 -> 走 vPg。"""
        try:
            for m in re.finditer(r"\b(?:from|join)\s+([A-Za-z_][\w]*)\b",
                                 sql, re.IGNORECASE):
                t = m.group(1)
                if "." not in t and t.lower().startswith(cls._PG_PREFIXES):
                    return True
        except Exception:
            pass
        return False

    def __init__(self, vdf=None, vpg=None, get_months=None, get_days=None,
                 get_weeks=None, get_modify_times=None, formatter=None,
                 prod_today=None, run_date=None, log=None, tz_offset_hours=0,
                 extra_ns=None, check_rule_fn=None, check_inline_fn=None,
                 spark=None):
        self._vdf = vdf
        self._vpg = vpg
        self._get_months = get_months
        self._get_days = get_days
        self._get_weeks = get_weeks
        self._get_modify_times = get_modify_times
        self._formatter = formatter
        self._prod_today = prod_today
        self.tz_offset_hours = tz_offset_hours   # get_modify_times 若是 UTC，用 VSQL_TZ=7 换算
        self.run_date = run_date or ""
        self.log = log or (lambda msg: None)
        self._extra_ns = dict(extra_ns or {})    # 工作流注入的 Python API / 参数
        # G1/G2：外部能力注入点（末尾追加，保持既有位置参数兼容）
        self._check_rule_fn = check_rule_fn
        self._check_inline_fn = check_inline_fn
        self._spark = spark

    # ---------- 执行 ----------

    def vdf(self):
        if self._vdf is None:
            raise RuntimeError("vDF 不可用：请在 p3/vools 环境运行，或注入 Runtime(vdf=...)")
        return self._vdf

    def run_sql(self, sql):
        return self.vdf()(sql)

    def _write_df_to_table(self, df, target, pcols, mode="overwrite",
                           row_expect=None):
        """把 DataFrame 动态分区写入目标表；补齐 Spark 2.x 三开关并恢复。

        row_expect: None=不做结果核验；{"min":n,"max":m,"expect":">0"}
                    =写前先算行数（结果核验 resgate），回执带 rows/empty。
        min/max/expect 任一有值 → 精确 count；否则只做 limit(1) 非空检查。
        """
        spark = getattr(df, "sparkSession", None)
        if spark is None:
            spark = self._spark
        if spark is None:
            try:
                from vools import vicspark
                spark = getattr(vicspark, "spark", None) or \
                    getattr(vicspark, "getSpark", lambda: None)()
            except Exception:
                spark = None
        if spark is None:
            raise RunRejected(
                "写入 %s 需要 df.sparkSession 或注入 "
                "Runtime(spark=...) 或 vools.vicspark（本模块不 import pyspark）" % target)
        conf_keys = ("spark.sql.sources.partitionOverwriteMode",
                     "hive.exec.dynamic.partition",
                     "hive.exec.dynamic.partition.mode")
        old_vals = {}
        for k in conf_keys:
            try:
                old_vals[k] = spark.conf.get(k)
            except Exception:
                pass
        try:
            spark.conf.set("spark.sql.sources.partitionOverwriteMode", "dynamic")
            spark.conf.set("hive.exec.dynamic.partition", "true")
            spark.conf.set("hive.exec.dynamic.partition.mode", "nonstrict")
            # 列名去重（对齐 Clip 2026-11-28）：union all 裸 null / 常量会让 df
            # 出现同名列（如 NULL×4），按名 select 会报 Reference 'xxx' is
            # ambiguous；insertInto 按位置写，先重命名成唯一名再重排分区列到末尾。
            names = [str(c) for c in df.columns]
            uniq, seen = [], {}
            for c in names:
                k = seen.get(c, 0) + 1
                seen[c] = k
                uniq.append(c if k == 1 else "%s__d%d" % (c, k))
            d = df.toDF(*uniq) if uniq != names else df
            order = [c for c in uniq if c not in pcols]
            order += [c for c in pcols if c in uniq]
            out = d.select(*order)
            # 结果核验：写入前先确认产出非空，避免用空结果覆盖掉好数据
            rows = None
            empty = None
            if row_expect is not None:
                exact = any(row_expect.get(k) is not None
                            for k in ("min", "max", "expect"))
                if exact:
                    rows = int(out.count())
                    empty = (rows == 0)
                else:
                    empty = (out.limit(1).count() == 0)
                self.log("resgate %s rows=%s empty=%s" % (target, rows, empty))
            out.write.mode(mode).insertInto(target)
        finally:
            for k, v in old_vals.items():
                try:
                    spark.conf.set(k, v)
                except Exception:
                    pass
        return {"table": target, "mode": mode, "part_cols": pcols,
                "rows": rows, "empty": empty}

    def _df_create_only(self, df, target, pcols):
        """建表：优先 DataFrame.create_only / df_ext；否则用 Spark 原生 saveAsTable。"""
        co = getattr(df, "create_only", None)
        if co is None:
            try:
                import df_ext
                co = lambda t, part_cols=None, drop_if_exists=False: \
                    df_ext._df_create_only(df, t, part_cols, drop_if_exists)
            except Exception:
                co = None
        try:
            if co is not None:
                return co(target, part_cols=pcols, drop_if_exists=False)
            # Spark 原生兜底：saveAsTable 按分区列建表（2.4/3.5/4.1 通用）
            spark = getattr(df, "sparkSession", None) or self._spark
            if spark is None:
                raise RunRejected(
                    "create table ... 需要 DataFrame.create_only / df_ext "
                    "或 df.sparkSession（saveAsTable 兜底）")
            # 只写空 schema 建表，数据仍由 _write_df_to_table 的 insertInto 写入，
            # 避免 saveAsTable + insertInto 双重写入
            empty = df.limit(0)
            writer = empty.write
            if pcols:
                writer = writer.partitionBy(*pcols)
            writer.mode("overwrite").saveAsTable(target)
            return {"table": target, "via": "saveAsTable"}
        except Exception as exc:
            # 表已存在 → 视为幂等成功，继续写入（or create table 语义）
            if re.search(r"(?i)already\s+exists|表.*已存在|relation .* exists",
                         str(exc)):
                return None
            raise

    def _create_or_insert(self, rest, target, pcols, mode="overwrite",
                          ensure_table=False, row_expect=None):
        """跑尾部返回表的 SQL 得到 df，按需建表，再动态分区写入。"""
        from .ordinals import expand_ordinals
        df = self.vdf()(expand_ordinals(rest))
        info = None
        if ensure_table:
            info = self._df_create_only(df, target, pcols)
        wr = self._write_df_to_table(df, target, pcols, mode=mode,
                                     row_expect=row_expect)
        return {"table": target, "part_cols": pcols, "create_only": info,
                "rows": wr.get("rows"), "empty": wr.get("empty")}

    def run_statement(self, sql, row_expect=None):
        """执行一条语句（vsql 段的统一入口）。

        除普通 SQL 外，额外支持两种「自制」写法：

        1) insert [into|overwrite] [table] T [partition(...)] with ...
           —— 重排成 with ... insert ... select ... 后交给 Spark；
              分区表配合 `set spark.sql.sources.partitionOverwriteMode=dynamic;`
              即只覆盖本次产出的分区。

        2) create table [if not exists] T partition(...) as|with ...
           —— 用 DataFrame 的 schema 建表（DataFrame.create_only），
              再按动态分区 overwrite 写入；兼容 `as` 前缀作为旧写法。

        row_expect: 结果核验（resgate）参数；非 None 时写入前先算行数，
        所有走 _write_df_to_table / _create_or_insert 的分支透传。
        """
        head = _skip_lead(sql or "")
        if not head:
            return None

        # G5 幂等透传：以 WITH 开头的语句视为已规整形态（多来自 emitter emit
        # 后回灌），直接交给 vDF，不再走下面的 insert/create 重排。
        if head.lower().startswith("with"):
            return self.run_sql(head)

        m = _INSERT_HDR.match(head)
        if m:
            # 静态分区 insert（partition(ds='...')）交给 Spark 原生执行，
            # 不走 vDF 动态写入；对齐 Clip 在 insert 分支放行、仅 create 拒绝。
            if _has_static_part(m.group("part")):
                return self.run_sql(head)
            target = m.group("target")
            pcols = _parse_part_cols(m.group("part"))
            rest = head[m.end():].lstrip()
            m_as = re.match(r"^as\b", rest, re.I)
            if m_as:
                rest = rest[m_as.end():].lstrip()
            is_overwrite = bool(re.match(r"^insert\s+overwrite\b", head, re.I))
            mode = "overwrite" if is_overwrite else "append"

            # or create table：表不存在先建表，再写入；尾部接任意返回表的 SQL
            if m.group("orcreate"):
                return self._create_or_insert(rest, target, pcols,
                                              mode=mode, ensure_table=True,
                                              row_expect=row_expect)

            # 表返回语句（show partitions / show databases / describe / values）直接跑 df 写入
            if _TABLE_RETURN_HDR.match(rest):
                return self._create_or_insert(rest, target, pcols,
                                              mode=mode, ensure_table=False,
                                              row_expect=row_expect)

            # with ... select：重排成 with 前缀 + select（Spark 方言惯例）
            if rest.lower().startswith("with"):
                prefix = m.group(0).strip()
                cte, sel = split_cte_select(rest)
                if not sel:
                    raise RunRejected("insert ... with 里找不到顶层 select")
                return self.run_sql(cte + " " + prefix + " " + sel)

            # 普通 select：直接交给 vDF（Spark 原生 insert into ... select 合法）
            if rest.lower().startswith("select"):
                return self.run_sql(head)

        mc = _CREATE_HDR.match(head)
        if mc:
            rest = head[mc.end():].lstrip()
            # 容许 as 前缀：create ... as select / as with ... select
            # （用 \b 边界，"asset" 等标识符不会被误剥）
            m_as = re.match(r"^as\b", rest, re.I)
            if m_as:
                rest = rest[m_as.end():].lstrip()
            if not (rest.lower().startswith(("with", "select")) or
                    _TABLE_RETURN_HDR.match(rest)):
                return self.run_sql(head)
            target = mc.group(2)
            pcols = _parse_part_cols(mc.group(3))
            return self._create_or_insert(rest, target, pcols,
                                          mode="overwrite", ensure_table=True,
                                          row_expect=row_expect)

        return self.run_sql(head)

    # ---------- 关键表到达检查（vic_tb_part_daily + 规则） ----------

    def _load_tb_meta(self):
        """G1：按 vools.pyk.tb_meta → tb_meta 顺序找 tb_meta；均失败抛明确 VsqlError。"""
        try:
            from vools.pyk import tb_meta
            return tb_meta
        except ImportError:
            pass
        try:
            import tb_meta
            return tb_meta
        except ImportError:
            raise VsqlError(
                "@check 规则判定需要 tb_meta：请安装 vools-pyk，或注入 "
                "Runtime(check_rule_fn=..., check_inline_fn=...)")

    def check_rule(self, rule_key, run_date=None):
        """@check rule=xxx：按规则表判定（predict 优先于 op/threshold）。

        G1：优先用注入的 check_rule_fn；否则按 vools.pyk.tb_meta → tb_meta
        顺序加载，均失败抛明确 VsqlError（不再被笼统包成 check 执行异常）。
        """
        if self._check_rule_fn is not None:
            return self._check_rule_fn(rule_key, run_date or self.run_date)
        tb_meta = self._load_tb_meta()
        return tb_meta.check(rule_key, run_date or self.run_date)

    def check_inline(self, opts, run_date=None):
        """@check tb=db.tb ...：临时规则，不落规则表。依赖 tb_meta 同上。"""
        if self._check_inline_fn is not None:
            return self._check_inline_fn(opts, run_date or self.run_date)
        tb_meta = self._load_tb_meta()
        db, tb = tb_meta.split_tb(opts.get("tb") or "")
        rule = {"rule_key": "inline:%s.%s" % (db, tb),
                "db_name": db, "tb_name": tb,
                "part_selector": opts.get("part") or "latest",
                "fixed_ds": opts.get("fixed") or "",
                "metric": opts.get("metric") or "nonempty",
                "metric_col": opts.get("col") or "",
                "op": opts.get("op") or ">=",
                "threshold": opts.get("thr"),
                "predict": opts.get("predict") or ""}
        return tb_meta.check_rule_dict(rule, run_date or self.run_date)

    # ---------- @run / @check assert 取数 ----------

    def _shape(self, obj):
        """统一成 (cols, rows)；兼容 Spark DF / [(cols,rows)] / list[dict|tuple|scalar]。"""
        if obj is None:
            return [], []
        if isinstance(obj, tuple) and len(obj) >= 2 and isinstance(obj[0], (list, tuple)):
            cols = [str(c) for c in obj[0]]
            rows = []
            for r in list(obj[1] or []):
                if isinstance(r, dict):
                    rows.append([r.get(c) for c in cols])
                elif isinstance(r, (list, tuple)):
                    rows.append(list(r))
                else:
                    rows.append([r])
            return cols, rows
        if hasattr(obj, "collect") and hasattr(obj, "columns"):
            cols = [str(c) for c in obj.columns]
            rows = []
            for r in obj.collect():
                if isinstance(r, dict):
                    rows.append([r.get(c) for c in cols])
                elif isinstance(r, (list, tuple)):
                    rows.append(list(r))
                else:
                    rows.append([r[i] for i in range(len(cols))])
            return cols, rows
        if isinstance(obj, (list, tuple)):
            cols, rows = [], []
            for r in obj:
                if isinstance(r, dict):
                    if not cols:
                        cols = list(r.keys())
                    rows.append([r.get(k) for k in cols])
                elif isinstance(r, (list, tuple)):
                    rows.append(list(r))
                else:
                    if not cols:
                        cols = ["c0"]
                    rows.append([r])
            if not cols:
                cols = ["c0"]
            return cols, rows
        raise RunShapeError("无法识别的查询结果类型：%s" % type(obj).__name__)

    def _exec_query(self, sql, vpg=False):
        if not vpg and self._looks_pg(sql):
            vpg = True
            self.log("[auto] 检测到裸 vic_ 表名，自动切 vPg（等价 @run_pg）")
        fn = self._vpg if vpg else self.vdf()
        if fn is None:
            raise RuntimeError("vPg 不可用：请在 p3/vools 环境运行，或注入 Runtime(vpg=...)")
        return self._shape(fn(sql))

    def query_values(self, sql, vpg=False, sep=",", distinct=False, limit=1000):
        """执行只读单列查询，返回 sep 拼接的字符串（NULL 跳过）。"""
        s = guard_readonly(sql, "@run_pg" if vpg else "@run")
        q = "select distinct * from (%s) _vsql_t" % s if distinct else s
        if limit:
            q = "select * from (%s) _vsql_t limit %d" % (q, int(limit))
        cols, rows = self._exec_query(q, vpg)
        if len(cols) != 1:
            raise RunShapeError("@run 结果必须单列，实际 %d 列：%s"
                                % (len(cols), ",".join(cols)[:120]))
        vals = [r[0] for r in rows if r and r[0] is not None]
        if not vals:
            self.log("[run] 查询结果为空")
        return sep.join([str(v) for v in vals])

    def assert_value(self, sql, expect=None, vpg=False):
        """只读断言：单行单列；返回实际值，不通过抛 AssertFailed/AssertShapeError。"""
        s = guard_readonly(sql, "@check assert")
        q = "select * from (%s) _vsql_a limit 2" % s
        cols, rows = self._exec_query(q, vpg)
        if len(cols) != 1:
            raise AssertShapeError("assert 必须单列，实际 %d 列：%s"
                                   % (len(cols), ",".join(cols)[:120]))
        if len(rows) != 1:
            raise AssertShapeError("assert 必须单行，实际 %d 行" % len(rows))
        val = rows[0][0]
        if expect:
            m = re.match(r"^(>=|<=|!=|==|=|>|<)\s*(.+)$", str(expect).strip())
            if not m:
                raise AssertFailed("expect 语法错：%s（示例 expect=>0）" % expect)
            op, num = m.group(1), m.group(2)
            try:
                a, b = float(val), float(num)
            except Exception:
                raise AssertFailed("expect 需要数值，实际值=%r 期望=%r" % (val, num))
            ok = {">": a > b, ">=": a >= b, "<": a < b, "<=": a <= b,
                  "=": a == b, "==": a == b, "!=": a != b}[op]
            if not ok:
                raise AssertFailed("expect %s 未通过（实际=%s）" % (expect, val))
            return val
        sval = "" if val is None else str(val).strip().lower()
        if sval in ("", "0", "false", "null"):
            raise AssertFailed("断言值 %r 视为未通过（0/空/false/null）" % (val,))
        return val

    def check_tables_wait(self, tables, need=None, interval=120, timeout=1800):
        """反复检查直到全部当天更新或超时；返回最后一次 (ok, fails)。"""
        import time
        interval = max(1, int(interval or 120))
        deadline = time.time() + max(0, int(timeout or 0))
        while True:
            ok, fails = self.check_tables(tables, need=need, cache=None)
            if ok or time.time() >= deadline:
                return ok, fails
            self.log("[check] 还有 %d 张表未更新，%ds 后重试" % (len(fails), interval))
            time.sleep(interval)

    # ---------- 变量表达式 ----------

    def namespace(self, ctx):
        """@var 表达式命名空间 = base_ctx + 已定义的 flow_ctx（SYNTAX §3.2）。"""
        ns = self.base_ctx()
        ns.update(dict(ctx))
        return ns

    def eval_expr(self, expr, ctx):
        val = eval(expr, {"__builtins__": dict(_SAFE_BUILTINS)}, self.namespace(ctx))
        if val is None:
            return ""
        if isinstance(val, (list, tuple, set)):
            return ",".join([str(x) for x in val])
        return str(val)

    # ---------- 渲染 ----------

    def formatter(self, text, ctx):
        if self._formatter is not None:
            return self._formatter(text, dict(ctx))
        kw = dict(ctx)
        # formatEx 以 run_date 为日期基准（{run_date+1} / {run_month-1&1} 等）；
        # 显式注入本次运行日，避免落到 vools 全局 vicrun_date（回溯/本地 emit 错位）。
        # 对齐 Clip vsql_runtime.py:770-771。
        if self.run_date and not kw.get("run_date"):
            kw["run_date"] = self.run_date
        try:
            from vools import vicText
            return vicText(text).formatEx(**kw)
        except Exception:
            # 兜底：只替换 {name}，不递归
            return re.sub(r"\{([A-Za-z_]\w*)\}",
                          lambda m: str(kw.get(m.group(1), m.group(0))), text)

    @staticmethod
    def refs_of(text):
        """取出 $X / ${X} 引用名（$$ 视作转义；`{{…$…}}` 花括号内的 `${X}` 也算）。"""
        t, store = _mask_escapes(text)
        names = [m.group(1) or m.group(2) for m in _REF.finditer(t)]
        for k, v in store.items():
            if k.startswith("\x00B"):
                names.extend(_REF_BRACED.findall(v))
        return names

    def base_ctx(self):
        """SYNTAX §3：执行器注入的 base_ctx（只供 @var bind 期求值/引用绑定）。

        渲染器**不消费、不校验**本命名空间：未绑定的 `${X}` 原样透传。
        """
        ns = {"run_date": self.run_date,
              "run_date_std": _to_std_date(self.run_date),
              "day_add": _day_add,
              "get_months": self._get_months,
              "get_days": self._get_days,
              "get_weeks": self._get_weeks,
              "vDF": self._vdf, "vPg": self._vpg}
        ns.update(self._extra_ns)
        return ns

    def render(self, text, flow_ctx, mode="lenient"):
        """SYNTAX §3/§3.1 双上下文渲染。

        - `lenient`（默认）：只替换 `${X} ∈ flow_ctx`，其余原样透传（上层预渲染；
          未绑定由 lint `W_VAR_UNBOUND` 软提示）。
        - `strict`（执行层）：未绑定普通占位符抛 `MissingVar`；用 run_date* 日期
          占位符却未显式绑定 `run_date` 抛 `DateUnbound`（E_DATE_UNBOUND）；
          日期表达式非法/无法落地（渲染后仍残留）抛 `DateExprError`（E_DATE_EXPR）。
        """
        strict = (str(mode).lower() == "strict")
        ctx = flow_ctx
        masked, store = _mask_escapes(text)
        kept = {}        # 哨兵 -> 未绑定占位符原文
        unbound = set()  # strict：未绑定的普通占位符名

        # strict 预检（SYNTAX §3.1）：用 run_date* 日期占位符但 flow_ctx 无显式
        # `run_date <- run_date` 绑定 → 执行层拒绝。
        if strict and "run_date" not in ctx:
            seen = [m.group(0) for m in _DATE_PH_R.finditer(text)
                    if _DATE_FAMILY_R.match(m.group(1) or m.group(2))]
            if seen:
                raise DateUnbound(
                    "run_date* placeholder without explicit "
                    "`run_date <- run_date` binding: "
                    + ", ".join(sorted(set(seen))[:5]))

        def keep(token, name=None):
            key = "\x00U%d\x00" % len(kept)
            kept[key] = token
            if strict and name:
                unbound.add(name)
            return key

        # `{{…$…}}` 内的 ${X}（对齐 mbt 按 $ 切块：花括号保字面、变量照常替换）。
        for k, v in list(store.items()):
            if k.startswith("\x00B"):
                def _inner(m):
                    n = m.group(1)
                    return str(ctx[n]) if n in ctx else keep(m.group(0), n)
                store[k] = _REF_BRACED.sub(_inner, v)

        def _braced(m):
            n = m.group(1)
            return ("{%s}" % n) if n in ctx else keep(m.group(0), n)
        t = re.sub(r"\$\{([A-Za-z_]\w*)\}", _braced, masked)

        # `${<非纯标识符>}`（如日期表达式 `${run_date-1}` / `${run_month-1&1}`）：
        # 剥 `$` 归一为 `{…}`，交 formatEx 计算——对齐 Clip `vsql_runtime.render`
        # （`${run_date-1}` → `20261202`）；纯标识符 `${X}` 已在上一步处理，
        # 未绑定者以哨兵原样保留（SYNTAX §3 透传，不在此命中）。
        t = re.sub(r"\$\{([^{}]+)\}", r"{\1}", t)

        def _plain(m):
            n = m.group(1)
            return ("{%s}" % n) if n in ctx else keep(m.group(0), n)
        t = re.sub(r"\$([A-Za-z_]\w*)", _plain, t)

        out = self.formatter(t, ctx)

        # strict：渲染后仍残留 run_date* 占位符 → 日期表达式非法/无法落地。
        # 在还原字面花括号哨兵之前判定，避免 `{{run_date}}` 字面被误判。
        if strict:
            for m in _DATE_PH_R.finditer(out):
                if _DATE_FAMILY_R.match(m.group(1) or m.group(2)):
                    raise DateExprError(
                        "unresolved date expression: " + m.group(0))

        out = out.replace("\x00DOLLAR\x00", "$")
        # 反向还原：花括号掩码值里可内嵌 $$ 掩码键，先还原花括号、再还原 $$ 键。
        for k, v in list(store.items())[::-1]:
            out = out.replace(k, v)
        for k, v in kept.items():
            out = out.replace(k, v)

        if strict and unbound:
            raise MissingVar(";".join(sorted(unbound)))
        return out

    def resolve_fragment(self, path, base_dir):
        """SYNTAX §4.6：读入 `--@include` 片段原文（变量替换由统一 render 完成）。

        相对路径以 job.base_dir 解析；缺失文件 fail-closed 报 E_SQL_NO_FILE。
        """
        p = path if os.path.isabs(path) else os.path.join(base_dir or "", path)
        if not os.path.isfile(p):
            raise VsqlError("[E_SQL_NO_FILE] @include 片段不存在：%s" % p)
        with open(p, "r", encoding="utf-8") as f:
            return f.read()

    def configured_dialects(self):
        """SYNTAX §4.12：已配置 runtime 的方言集（sqlite 恒在，其余按注入能力）。"""
        out = ["sqlite"]
        if self._vpg is not None:
            out.append("pg")
        if self._vdf is not None or self._spark is not None:
            out.append("spark")
        for d in (self._extra_ns.get("dialects") or []):
            if d not in out:
                out.append(d)
        return out

    def require_dialect(self, name, available=None):
        """段 --@dialect 的 runtime 未配置则 fail-closed，列出可用方言。"""
        if not name:
            return
        avail = list(available) if available is not None else self.configured_dialects()
        if name not in avail:
            raise VsqlError(
                "[E_DIALECT_RUNTIME] 方言 %s 未配置 runtime（可用方言：%s）"
                % (name, "|".join(avail) or "无"))

    # ---------- 检查站 ----------

    def prod_date(self):
        """生产成本地当天（yyyy-MM-dd）。

        分区目录 mtime 是 UTC（vTb.part_times 同源），生产在 WIB=UTC+7，
        这里用 utcnow + tz_offset_hours 得到本地日期，避免凌晨跑批时误判成"昨天"。
        """
        if self._prod_today is not None:
            return self._prod_today() if callable(self._prod_today) else self._prod_today
        import datetime
        return (datetime.datetime.utcnow() +
                datetime.timedelta(hours=self.tz_offset_hours)).strftime("%Y-%m-%d")

    def local_date_of(self, last):
        """modify_time(UTC) -> 本地日期字符串；解析失败退回前 10 位。"""
        s = str(last)
        try:
            import datetime
            dt = datetime.datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S")
            return (dt + datetime.timedelta(hours=self.tz_offset_hours)).strftime("%Y-%m-%d")
        except Exception:
            return s[:10]

    def check_tables(self, tables, need=None, cache=None):
        """依赖闸门 depgate：判定依赖表是否已到达。返回 (ok, failures)。

        failures=[(table, part_spec, reason)]。

        判定链路（对齐 Clip 2026-11-28，与 precheck 一致）：
          1) tb_meta.probe（当日事实缓存优先）：缓存命中直接判定；
          2) 缓存未命中或缓存分区落后 run_date → 才真正探测并落盘；
          3) 无 tb_meta（本地单测）→ 退回 get_modify_times 倒排首条。
        cache key 为 (table, want_ds)，避免跨日期复用。
        """
        # 期望日：need= 显式指定 > 运行日 run_date > 生产成本地当天
        want = need or self.run_date or self.prod_date()
        want_ds = str(want).replace("-", "")[:8]
        cache = {} if cache is None else cache
        fails = []
        for t in tables:
            key = (t, want_ds)
            if key in cache:
                ok, last, reason = cache[key]
            else:
                ok, last, reason = self._depgate_one(t, want_ds)
                cache[key] = (ok, last, reason)
            if not ok:
                fails.append((t, last, reason))
        return (len(fails) == 0), fails

    def _depgate_one(self, table, want_ds):
        """单表 depgate：tb_meta 探针（缓存优先）→ (ok, part_spec, reason)。"""
        try:
            import tb_meta
        except Exception:
            # 本地无 tb_meta：退回老逻辑（get_modify_times）
            return self._check_one(table, want_ds)
        try:
            db, tb = tb_meta.split_tb(table)
        except Exception as e:
            return False, None, "表名非法: %s" % str(e)[:120]
        if not tb:
            return False, None, "表名为空"
        try:
            rec = tb_meta.probe(db, tb, selector="latest", run_date=want_ds,
                                count=True, write=True)
        except Exception as e:
            return False, None, "probe 异常: %s" % str(e)[:180]
        src = rec.get("src") or ""
        part = rec.get("part_spec") or ""
        pds = str(rec.get("part_ds") or "")
        if rec.get("err"):
            return False, part, "probe 失败(%s): %s" % (src, rec.get("err"))
        if rec.get("has_ds_part") == 1:
            if pds and pds >= want_ds:
                return True, "%s src=%s rows=%s" % (part, src, rec.get("row_cnt")), ""
            return False, part, "stale(part_ds=%s<%s src=%s)" % (
                pds or "-", want_ds, src)
        # 非分区/全量表：只认「有数据」
        try:
            n = int(rec.get("row_cnt"))
        except Exception:
            n = None
        if n is None:
            return False, part, "非分区表无法取行数(src=%s)" % src
        if n > 0:
            return True, part, ""
        return False, part, "empty(row_cnt=0 src=%s)" % src

    # ---------- 结果核验 resgate ----------

    def result_check(self, res, min_rows=None, max_rows=None, expect=None):
        """对 DataFrame / 写入结果做行数核验（对齐 Clip 2026-11-28）。

        返回 dict: {kind: df|write|none, rows: int|None, empty: bool|None,
                   bad: bool, actual: int|None}
        - 默认只做 limit(1) 非空检查（便宜）；
        - 给了 min_rows/max_rows/expect 才做精确 count。
        """
        info = {"kind": "none", "rows": None, "empty": None, "bad": False,
                "actual": None}
        if res is None:
            return info
        if isinstance(res, dict):
            # _write_df_to_table 回执
            info["kind"] = "write"
            info["rows"] = res.get("rows")
            info["empty"] = res.get("empty")
            if info["rows"] is not None:
                info["actual"] = info["rows"]
            return info
        if not (hasattr(res, "limit") and hasattr(res, "columns")):
            return info
        info["kind"] = "df"
        need_exact = (min_rows is not None or max_rows is not None
                      or expect not in (None, ""))
        if need_exact:
            try:
                n = int(res.count())
            except Exception as e:
                info["err"] = "count 失败: %s" % str(e)[:120]
                return info
            info["rows"] = n
            info["actual"] = n
            info["empty"] = (n == 0)
            return info
        try:
            info["empty"] = (res.limit(1).count() == 0)
        except Exception as e:
            info["err"] = "非空检查失败: %s" % str(e)[:120]
        return info

    @staticmethod
    def _row_ok(n, min_rows=None, max_rows=None, expect=None):
        """行数是否满足 min/max/expect（expect 支持 >、>=、<、<=、=）。"""
        if n is None:
            return True
        if min_rows is not None and n < int(min_rows):
            return False
        if max_rows is not None and n > int(max_rows):
            return False
        if expect not in (None, ""):
            exp = str(expect).strip()
            m = re.match(r"^(>=|<=|>|<|=)\s*(\d+)$", exp)
            if m:
                op, thr = m.group(1), int(m.group(2))
                return {">=": n >= thr, ">": n > thr,
                        "<=": n <= thr, "<": n < thr, "=": n == thr}[op]
            if exp.isdigit():
                return n >= int(exp)
        return True

    def _check_one(self, table, want):
        try:
            df = self._get_modify_times(table)
        except Exception as e:
            return False, None, "get_modify_times 失败: %s" % e
        # 倒排取第一条
        try:
            if hasattr(df, "orderBy"):
                rows = df.orderBy("modify_time", ascending=False).limit(1).collect()
            elif hasattr(df, "sort_values"):
                rows = [df.sort_values("modify_time", ascending=False).iloc[0].to_dict()]
            else:
                rows = list(df)[:1]
        except Exception as e:
            return False, None, "读取更新时间失败: %s" % e
        if not rows:
            return False, None, "无分区/无更新时间"
        row = rows[0]
        last = row.get("modify_time") if hasattr(row, "get") else row["modify_time"]
        if last is None:
            return False, None, "modify_time 为空"
        ld = self.local_date_of(last)
        # 期望日可能是 yyyymmdd（depgate 退回路径）或 yyyy-MM-dd（旧调用），统一去掉 - 再比
        if ld.replace("-", "") == str(want).replace("-", "")[:8]:
            return True, last, ""
        return False, last, "last=%s（按 %+dh 折算 %s）≠ 期望 %s" % (
            str(last)[:19], self.tz_offset_hours, ld, str(want)[:10])

    # ---------- 落盘 ----------

    def save_sql(self, text, target, sql_name, loop_vals):
        """target 为 .sql 文件路径，或目录（此时按命名规则拼文件名）。"""
        if target.lower().endswith(".sql"):
            path = target
        else:
            base = sql_name or "seg"
            if loop_vals:
                base += "_" + "_".join(["%s=%s" % (k, v) for k, v in loop_vals.items()])
            path = os.path.join(target, base + ".sql")
        d = os.path.dirname(os.path.abspath(path))
        if d and not os.path.isdir(d):
            os.makedirs(d)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text if text.endswith("\n") else text + "\n")
        self.log("[save] %s -> %s (%dB)" % (sql_name or "-", path, len(text)))
        return path


def _load_vools(name, *cands):
    for mod in cands:
        try:
            m = __import__(mod, fromlist=[name])
        except Exception:
            continue
        fn = getattr(m, name, None)
        if fn is not None:
            return fn
    return None


def default_runtime(run_date=None, log=None, extra_ns=None):
    """按 p3/vools 现状装配；缺什么就留 None（用到时给明确报错）。"""
    # 2026-11-30 W2：库栈下 vDF/vPg 落在独立分发 pyk 的 vools.pyk.df，
    # 顶层 vools 命名空间没有回填（patch.py 不注入）。候选顺序先 monolith vools
    # （p3 平台优先，语义不变），再 vools.pyk.df（库栈 + pyk）。
    # 未装 pyk 时 __import__ 抛 ImportError 被 _load_vools 吞掉，vdf 仍为 None，
    # 纯编译路径行为不变。
    vdf = _load_vools("vDF", "vools", "vools.pyk.df")
    vpg = _load_vools("vPg", "vools", "vools.pyk.df")
    gm = _load_vools("get_months", "vools", "vdate", "vools.vdate")
    gd = _load_vools("get_days", "vools", "vdate", "vools.vdate")
    gw = _load_vools("get_weeks", "vools", "vdate", "vools.vdate")
    gmt = _load_vools("get_modify_times", "vools")
    try:
        tz = int(os.environ.get("VSQL_TZ", "0") or 0)
    except ValueError:
        tz = 0
    return Runtime(vdf=vdf, vpg=vpg, get_months=gm, get_days=gd,
                   get_weeks=gw, get_modify_times=gmt,
                   run_date=run_date, log=log, tz_offset_hours=tz,
                   extra_ns=extra_ns)
