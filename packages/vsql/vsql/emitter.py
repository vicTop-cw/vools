# -*- coding: utf-8 -*-
"""vools.sql.vsql.emitter — IR 节点 -> 目标方言 SQL（首批 spark / postgres）。

2026-11-24 W2（计划 §3-W2 方言接入设计）：基于 vools.sql.core.emitter 的
独立 SqlEmitter 抽象，把 vsql IR 节点发射成目标方言 SQL；与连接向的
`Dialect` 抽象并存，互不影响。

IR 节点（dict）约定：
    {"kind": "select",    "text": <select 语句文本>}
    {"kind": "insert",    "prefix": <insert 头，如 'INSERT INTO t'>,
                           "cte": <'WITH ...' 或 None>,
                           "select": <select 语句文本>,
                           "text": <原文>}
    {"kind": "statement", "text": <任意语句文本>}   # 未知语句，原样透传

A2.3 INSERT + WITH 位置重排：
    输入  INSERT INTO t WITH x AS (...) SELECT ...
    - spark  emitter -> WITH x AS (...) INSERT INTO t SELECT ...
      （Spark 2.4.3 只允许 WITH 在最前；与真源 vsql_runtime.run_statement
        的重排形态一致）
    - postgres emitter -> INSERT INTO t WITH x AS (...) SELECT ...
      （PostgreSQL 允许 WITH 直接挂在 INSERT 的 SELECT 侧，原文即合法形态）

未知语句原样透传（不做方言改写）。

G5 回灌契约（写死，双侧共同遵守）：
    emit 后的 SQL **不得**回灌 `runtime.Runtime.run_statement` 再做 insert/create
    重排——那会把已发射的 WITH ... INSERT ... 二次拆解导致方言漂移。唯一例外：
    以 `WITH` 开头的语句视为幂等形态，run_statement 会直接透传给 vDF 不重排。
    因此「emit 输出 → run_statement」仅在该输出以 WITH 开头时安全。
"""
import re

# vN 镜像（W3）：随顶层 vsql wheel 自带 emitter 基座，
# 不依赖 vools.sql.core —— p3 单文件 monolith vools.py 没有 sql 子包。
from ._emitter_core import (
    SqlEmitter, register_emitter, get_emitter,
)
from .runtime import _INSERT_HDR, _skip_lead, split_cte_select
from .ordinals import expand_ordinals

__all__ = [
    "VsqlSqlEmitter", "SparkEmitter", "PostgresEmitter",
    "OracleEmitter", "SqliteEmitter",
    "statement_to_ir", "select_node", "statement_node",
    "emit_statement",
]

_WITH_HEAD = re.compile(r"^with\b", re.I)
_SELECT_HEAD = re.compile(r"^select\b", re.I)


# ---------------- IR 节点构造 ----------------

def select_node(text):
    return {"kind": "select", "text": text}


def statement_node(text):
    return {"kind": "statement", "text": text}


def statement_to_ir(text):
    """原始 SQL 语句文本 -> IR 节点。

    识别 insert [into|overwrite] [table] T [partition(...)] [WITH ...] SELECT ...
    （复用 runtime 的 _INSERT_HDR / split_cte_select，同一套解析口径）；
    其余一律 statement 透传节点。
    """
    head = _skip_lead(text or "")
    m = _INSERT_HDR.match(head)
    if not m:
        return statement_node(head or (text or ""))
    rest = head[m.end():].strip()
    prefix = m.group(0).strip()
    if rest and _WITH_HEAD.match(rest):
        cte, sel = split_cte_select(rest)
        if sel:
            return {"kind": "insert", "prefix": prefix,
                    "cte": cte.strip(), "select": sel.strip(),
                    "text": head}
        return statement_node(head)
    if rest and _SELECT_HEAD.match(rest):
        return {"kind": "insert", "prefix": prefix,
                "cte": None, "select": rest, "text": head}
    return statement_node(head)


# ---------------- 发射器 ----------------

class VsqlSqlEmitter(SqlEmitter):
    """vsql 通用发射器基类：select / 未知语句透传，insert 由子类定制。"""

    name = "vsql"

    def emit_node(self, ir):
        if isinstance(ir, str):
            return self._emit_text(ir)         # 文本：展开序数后透传
        if not isinstance(ir, dict):
            return str(ir)                     # 未知形态透传
        kind = ir.get("kind")
        if kind == "insert":
            return self._emit_insert(ir)
        # select / statement / 未识别节点：展开序数后原样透传
        return self._emit_text(ir["text"]) if "text" in ir else str(ir)

    def _emit_text(self, text):
        """所有方言共用：group by / order by 数字序数展开成表达式本体。"""
        return expand_ordinals(text) if text else text

    def _emit_insert(self, ir):
        prefix = (ir.get("prefix") or "").strip()
        cte = (ir.get("cte") or "").strip()
        sel = (ir.get("select") or "").strip()
        if not sel:
            return self._emit_text(ir.get("text") or (prefix + " " + cte).strip())
        # IR 节点的 insert 也必须展开序数：否则 Oracle 等不接受 group by 1 的
        # 方言拿到未展开 SQL；expand_ordinals 幂等，二次 emit 结果稳定。
        sel = self._emit_text(sel)
        if cte:
            cte = self._emit_text(cte)
        return self._insert_order(prefix, cte, sel)

    def _insert_order(self, prefix, cte, sel):
        """默认顺序：与输入一致（prefix + cte + select）；子类按方言重排。"""
        if cte:
            return "%s %s %s" % (prefix, cte, sel)
        return "%s %s" % (prefix, sel)


class SparkEmitter(VsqlSqlEmitter):
    """Spark 方言发射器（默认）。

    insert + with：Spark 2.4.3 只允许 WITH 在最前面，
    重排为 WITH ... INSERT ... SELECT ...（与真源 run_statement 重排形态一致）。
    """

    name = "spark"

    def supports(self, feature):
        return feature in ("insert_with_hoist", "cte_hoist",
                           "show_partitions", "show_databases",
                           "ordinal_as_expression")

    def _insert_order(self, prefix, cte, sel):
        if cte:
            return "%s %s %s" % (cte, prefix, sel)
        return "%s %s" % (prefix, sel)


class PostgresEmitter(VsqlSqlEmitter):
    """PostgreSQL 方言发射器。

    insert + with：PG 允许 WITH 直接挂在 INSERT 的 SELECT 侧，
    维持 INSERT INTO t WITH ... SELECT ... 的合法形态（原文不改写）。
    """

    name = "postgres"

    def supports(self, feature):
        return feature in ("cte_in_select", "ordinal_as_expression")


class OracleEmitter(VsqlSqlEmitter):
    """Oracle 方言发射器：无 WITH 提升；序数由基类展开成表达式本体。

    Oracle 不允许 GROUP BY 用 SELECT 别名，基类展开表达式本体正是其所需；
    SHOW PARTITIONS / SHOW DATABASES 不是 Oracle SQL，不声明该能力。
    """

    name = "oracle"

    def supports(self, feature):
        return feature in ("ordinal_as_expression",)


class SqliteEmitter(VsqlSqlEmitter):
    """SQLite 方言发射器：序数展开同基类（SQLite 原生支持序数，展开亦合法）。"""

    name = "sqlite"

    def supports(self, feature):
        return feature in ("ordinal_as_expression",)


# 四方言表返回语句能力声明（show partitions / show databases 仅 Spark/Hive）
_TABLE_SHOW_FEATURES = {
    "spark": ("show_partitions", "show_databases", "insert_with_hoist",
              "cte_hoist", "ordinal_as_expression"),
    "postgres": ("ordinal_as_expression",),
    "oracle": ("ordinal_as_expression",),
    "sqlite": ("ordinal_as_expression",),
}


def supports_table_show(dialect, feature):
    """方言是否支持某个表返回语句（show_partitions / show_databases）。

    '看方言' 的落点：调用方发射前查询，不支持时不发射或改写。
    """
    return feature in _TABLE_SHOW_FEATURES.get(str(dialect).lower(), ())


def emit_statement(text_or_ir, dialect=None):
    """便捷入口：按方言发射语句。

    - **结构化 IR**（dict，见 `statement_to_ir`）→ 走方言**结构发射**：含 Spark 的
      CTE 提升（`INSERT INTO t WITH ... SELECT` → `WITH ... INSERT INTO t SELECT`）
      与 INSERT/CTE 重排。
    - **字符串** → **逐字发射 + 序数展开**：**不做**结构重排（契约，见
      `test_oracle_emitter.py::...insert_with`）；需要 CTE 提升请先
      `statement_to_ir(text)` 再传本函数。

    方言名大小写不敏感（与 `supports_table_show` 一致）；未知方言 fail-fast
    抛 `UnknownEmitterError`（对齐 core/decorators.py BUG-462 口径）。
    """
    emitter = get_emitter(str(dialect).lower()) if dialect else get_emitter()
    return emitter.emit_node(text_or_ir)


# 首批注册：spark 为默认（幂等，重复 import 不炸）
register_emitter("spark", SparkEmitter, default=True, override=True)
register_emitter("postgres", PostgresEmitter, override=True)
register_emitter("oracle", OracleEmitter, override=True)
register_emitter("sqlite", SqliteEmitter, override=True)
