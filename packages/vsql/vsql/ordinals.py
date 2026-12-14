# -*- coding: utf-8 -*-
"""vools.sql.vsql.ordinals — GROUP BY / ORDER BY 数字序数展开（方言无关）。

Spark SQL 允许写 `group by 1, order by 2 desc`，但 Oracle / PostgreSQL /
SQLite 对方言行为不一致（Oracle 不允许 GROUP BY 用别名，PG/SQLite 允许序数
但不允许别名出现在 GROUP BY 的某些组合）。vsql 的统一做法：把序数替换成
SELECT 列表对应项的**表达式本体**，即去掉别名——

    select case when a > 0 then 1 else 0 end as flag, b from t group by 1
                                    -> group by case when a > 0 then 1 else 0 end

关键点（用户裁决）：`case ... end as xxx` 里的 `as xxx` 不能代替 1 占位，
必须展开表达式本体 `case ... end`，否则 Oracle 方言直接拒绝。

纯文本实现、零依赖、py3.6 兼容（禁 f-string / walrus）。对无法可靠解析的
语句一律原样返回，不抛错——保证任意 SQL 可安全穿过。
"""
import re

__all__ = ["expand_ordinals", "split_select_items", "strip_alias"]

# 尾部隐式别名判定时要排除的关键字（否则 `case ... end` 的 end 会被当别名）
_SQL_WORDS = frozenset((
    "end", "from", "where", "when", "then", "else", "as", "distinct",
    "desc", "asc", "nulls", "first", "last", "and", "or", "not", "is",
    "in", "like", "between", "case", "select", "by", "group", "order",
    "having", "limit", "union", "all", "on", "join", "left", "right",
    "inner", "outer", "full", "cross", "over", "partition", "rows",
    "range", "preceding", "following", "current", "row", "with", "using",
    "cast", "filter", "within", "interval", "true", "false", "offset",
    "fetch", "qualify", "lateral", "except", "intersect", "minus",
))

_CLAUSE_NEXT = {
    "group": frozenset(("having", "order", "limit", "union", "offset",
                        "fetch", "except", "intersect", "minus", "qualify")),
    "order": frozenset(("limit", "union", "offset", "fetch", "except",
                        "intersect", "minus")),
}


def _split_top(text, sep=","):
    """按顶层分隔符切分；跳过括号、单/双/反引号与 -- /* */ 注释。"""
    out, buf = [], []
    depth, quote, i, n = 0, None, 0, len(text)
    while i < n:
        ch = text[i]
        if quote:
            buf.append(ch)
            if ch == "\\" and quote != "]" and i + 1 < n:
                buf.append(text[i + 1])
                i += 2
                continue
            if ch == quote:
                if i + 1 < n and text[i + 1] == quote:
                    buf.append(text[i + 1])
                    i += 2
                    continue
                quote = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            buf.append(ch)
            i += 1
            continue
        if text.startswith("--", i):
            j = text.find("\n", i)
            j = n if j < 0 else j
            buf.append(text[i:j])
            i = j
            continue
        if text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            buf.append(text[i:j])
            i = j
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if depth == 0 and ch == sep:
            out.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
        i += 1
    out.append("".join(buf).strip())
    return out


def _iter_top_words(text):
    """产生顶层单词 (start, end, lower)；括号内/注释/字符串内的跳过。"""
    depth, quote, i, n = 0, None, 0, len(text)
    while i < n:
        ch = text[i]
        if quote:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == quote:
                if i + 1 < n and text[i + 1] == quote:
                    i += 2
                    continue
                quote = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            i += 1
            continue
        if text.startswith("--", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        if text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        if ch == "(":
            depth += 1
            i += 1
            continue
        if ch == ")":
            depth = max(0, depth - 1)
            i += 1
            continue
        if ch.isalpha() or ch == "_":
            j = i
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            if depth == 0:
                yield (i, j, text[i:j].lower())
            i = j
            continue
        i += 1


def strip_alias(item, allow_implicit=True):
    """去掉 SELECT 项的最外层别名，返回表达式本体。

    - `case when a>0 then 1 else 0 end as flag` -> `case when a>0 then 1 else 0 end`
    - `count(*) cnt` -> `count(*)`
    - `cast(x as int) as v` -> `cast(x as int)`（括号内的 as 不算）
    """
    s = (item or "").strip()
    if not s:
        return s
    # 显式 as（顶层）
    depth, quote, i, n = 0, None, 0, len(s)
    while i < n:
        ch = s[i]
        if quote:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == quote:
                if i + 1 < n and s[i + 1] == quote:
                    i += 2
                    continue
                quote = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            i += 1
            continue
        # 注释里的 `as` 不算别名（-- as y 曾导致 ORDER BY 被吞进注释）。
        # 与 _split_top 同口径：跳过注释体，但保留原文（s[:i] 仍含注释）。
        if s.startswith("--", i):
            j = s.find("\n", i)
            i = n if j < 0 else j
            continue
        if s.startswith("/*", i):
            j = s.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        if ch == "(":
            depth += 1
            i += 1
            continue
        if ch == ")":
            depth = max(0, depth - 1)
            i += 1
            continue
        if depth == 0 and s[i:i + 2].lower() == "as" and \
                (i == 0 or not (s[i - 1].isalnum() or s[i - 1] == "_")) and \
                (i + 2 == n or not (s[i + 2].isalnum() or s[i + 2] == "_")):
            tail = s[i + 2:].strip()
            # 别名支持裸标识符与带引号形式（"x" / `x` / [x]），否则
            # `a as "my col"` 会把别名本体带进 GROUP BY，Oracle 等方言拒绝。
            if re.match(r'^(?:[_A-Za-z][\w]*|"[^"]*"|`[^`]*`|\[[^\]]*\])$', tail):
                return s[:i].strip()
        i += 1
    # 隐式别名：尾部标识符（排除 SQL 关键字与运算符收尾）。
    # 先把注释内容遮成等长空格（保留索引），避免把 `-- as y` 里的 y 当别名。
    if allow_implicit:
        masked = list(s)
        j = 0
        while j < len(s):
            if s.startswith("--", j):
                k = s.find("\n", j)
                k = len(s) if k < 0 else k
                for p in range(j, k):
                    masked[p] = " "
                j = k
            elif s.startswith("/*", j):
                k = s.find("*/", j + 2)
                k = len(s) if k < 0 else k + 2
                for p in range(j, k):
                    masked[p] = " "
                j = k
            else:
                j += 1
        m = re.search(r"(?:^|\s)([A-Za-z_][\w]*)\s*$", "".join(masked))
        if m and m.group(1).lower() not in _SQL_WORDS:
            head = s[:m.start(1)].rstrip()
            if head and not head.endswith((".", "+", "-", "*", "/", ",",
                                           "(", "=", ">", "<", ":", "|")):
                return head
    return s


def split_select_items(select_part):
    """从 SELECT 列表片段取表达式本体列表（去 select/distinct 前缀与别名）。

    兼容两种入参：
      - 完整片段 `select a, b from ...`（取 select 后到 from 前）
      - 已去掉 select 关键字的列表片段 ` a, b `（expand_ordinals 内部用法）
    """
    s = (select_part or "").strip()
    m = re.match(r"(?is)^select\s+(distinct\s+|all\s+)?", s)
    if m:
        s = s[m.end():]
    else:
        # 已去 select 关键字的片段：兼容前导 distinct（如 `distinct a, b`）
        s = re.sub(r"(?is)^distinct\s+", "", s)
    return [strip_alias(x) for x in _split_top(s) if x]


def _find_pair(words, first, second, after=0):
    """按字符串位置 after 之后找第一个顶层关键字（second 为配对关键字）。"""
    for idx, (s, e, w) in enumerate(words):
        if s < after or w != first:
            continue
        if second is None:
            return (s, e, idx)
        if idx + 1 < len(words) and words[idx + 1][2] == second:
            return (s, words[idx + 1][1], idx)
    return None


def _clause_body_end(words, clause_idx, kind, n):
    """返回子句体结束位置（下一个顶层子句关键字起点）。"""
    for s, _e, _w in words[clause_idx + 1:]:
        if _w in _CLAUSE_NEXT.get(kind, ()):
            return s
    return n


def _replace_ordinals(body, exprs):
    items = _split_top(body)
    changed = False
    out = []
    for item in items:
        m = re.match(r"^\s*(\d+)\s*(.*)$", item, re.S)
        if not m:
            out.append(item)
            continue
        idx = int(m.group(1))
        tail = m.group(2).strip()
        # 只替换纯序数或带方向/修饰的序数；`1+2` 这类表达式不碰
        if idx < 1 or idx > len(exprs) or \
                (tail and not re.match(r"^(?i:(asc|desc|nulls\b))", tail)):
            out.append(item)
            continue
        new = exprs[idx - 1]
        # `select *` 的序数不展开：`group by *` / `order by t.*` 均为非法 SQL，
        # 宁可不展开（保持原序数），也不产出坏 SQL。
        if new.strip() == "*" or new.strip().endswith(".*"):
            out.append(item)
            continue
        if tail:
            new += " " + tail
        out.append(new)
        changed = True
    return (",".join(out) if changed else body), changed


def _top_level_semicolon(sql):
    """第一个顶层 `;` 的位置（跳过括号/字符串/注释）；无则返回 len(sql)。"""
    depth, quote, i, n = 0, None, 0, len(sql)
    while i < n:
        ch = sql[i]
        if quote:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == quote:
                if i + 1 < n and sql[i + 1] == quote:
                    i += 2
                    continue
                quote = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            i += 1
            continue
        if sql.startswith("--", i):
            j = sql.find("\n", i)
            i = n if j < 0 else j
            continue
        if sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == ";" and depth == 0:
            return i
        i += 1
    return n


def expand_ordinals(sql):
    """把顶层 GROUP BY / ORDER BY 的数字序数展开成 SELECT 表达式本体。

    解析失败或无可展开项时原样返回（零侵入）。WITH / CTE 内的顶层 SELECT
    会被正确识别；子查询内的序数不处理（其 SELECT 列表在另一层作用域）。
    多语句输入按**顶层 `;`** 逐条处理（不做跨语句串味——曾用第一条的 SELECT
    项去展开后续语句的序数，产出错值）。
    """
    if not sql or not isinstance(sql, str):
        return sql
    if not re.search(r"(?i)\b(group\s+by|order\s+by)\b", sql):
        return sql
    # 顶层 `;` 切分：只对第一条语句展开，其余原样保留（防跨语句串味）。
    semi = _top_level_semicolon(sql)
    if semi < len(sql):
        return expand_ordinals(sql[:semi]) + sql[semi:]
    words = list(_iter_top_words(sql))
    if not words:
        return sql
    # 顶层 SELECT（CTE 里的 SELECT 在括号内，不会被 iter 到）
    sel = None
    for w in words:
        if w[2] == "select":
            sel = w
            break
    if sel is None:
        return sql
    frm = _find_pair(words, "from", None, after=sel[1])
    if frm is None:
        return sql
    exprs = split_select_items(sql[sel[1]:frm[0]])
    if not exprs:
        return sql

    repls = []  # (start, end, replacement)
    for kind, first in (("group", "group"), ("order", "order")):
        pair = _find_pair(words, first, "by", after=frm[1])
        if pair is None:
            continue
        body_start = pair[1]
        body_end = _clause_body_end(words, pair[2] + 1, kind, len(sql))
        body = sql[body_start:body_end]
        new_body, changed = _replace_ordinals(body, exprs)
        if changed:
            # 保留与下一子句之间的分隔空白（body_end 紧邻 having/order 等关键字）
            if body and body[0].isspace():
                new_body = body[0] + new_body
            if body_end < len(sql) and sql[body_end - 1:body_end].isspace():
                new_body = new_body + " "
            repls.append((body_start, body_end, new_body))
    if not repls:
        return sql
    # 从后往前替换，避免位置偏移
    for start, end, new in reversed(repls):
        sql = sql[:start] + new + sql[end:]
    return sql
