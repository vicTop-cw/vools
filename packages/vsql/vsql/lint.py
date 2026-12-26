# -*- coding: utf-8 -*-
"""vools.sql.vsql.lint — 静态 lint（对齐 vsql-mbt `analyze/lint.mbt` 的 W7 规则集）。

纯分析：不连库、不执行、不渲染（对段原文做静态判定）。每条 finding 带 1-based
行号与人类可读原因。本仓是执行器，lint 为**建议性**：`LintReport.ok` 仅看是否有
error 级 finding；W 级只提示、不阻断。

规则码（对齐 mbt PLAN_DAG_MODES §5 / §15.4.2）：
  - E_ORDER_CONFLICT  同文件段 k 读表 T、段 k+1 写表 T（数据倒挂；正向自读合法）
  - W_UNCOVERED_DEP   文件内无 `--@after` 时，本地不产出的读表视为未覆盖
  - E_SQL_DUP         重复的 `@sql` 名字
  - E_LOOP_LIMIT      字面量循环实例数 > 5000（动态上限）
  - E_PARALLEL_VAR    `parallel_work_id` 引用未定义变量
  - E_SAVE_NO_WRITE   `--@save` 前置到无写表语句的 `@block`
  - W_CHECK_LEGACY    v0 legacy `@check <target> <op> <expected>`（弃用）
  - W_UNKNOWN_ANNOTATION 未知 `--@x`（解析层已透传，此处点名，防笔误）

与 mbt 的差异（本仓口径）：mbt 用**渲染后** SQL 归属读写表；本仓 lint 不渲染，
直接用段原文（`Segment.text`），故变量拼进表名的极端情形可能漏判——属建议性
lint 的可接受局限。
"""
import re

from .parser import (
    Segment, LoopNode, _DIALECTS, _SINK_ENDPOINTS,
    normalize_dialect, _parse_transform_spec,
)
from .errors import ParseError
from .runtime import Runtime, deps_of, writes_of, strip_sql_noise

__all__ = [
    "LintFinding", "LintReport", "lint", "lint_with_severity",
    "render_lint_text", "SEVERITY_LEVELS", "KNOWN_ANNOTATIONS",
]

# severity 合法取值（对齐 mbt lint_with_severity 的 "error" / "warning"）。
SEVERITY_LEVELS = ("error", "warning")

# 字面量循环展开上限（对齐 mbt E_LOOP_LIMIT：>5000 报错）。
_LOOP_DYNAMIC_CAP = 5000

# 已知注解名；`@run` 家族按前缀放行。其余 `--@x` 为未知注解（透传 + W_UNKNOWN_ANNOTATION）。
KNOWN_ANNOTATIONS = frozenset([
    "block", "loop", "endloop", "var", "check", "depgate", "resgate",
    "sql", "save", "after", "transform", "sink", "dialect", "render",
])

_ANN_RE = re.compile(r"^\s*--@([A-Za-z_][A-Za-z0-9_]*)")

# 日期表达式族（SYNTAX §3.1）：run_date / run_day / run_week / run_month /
# run_days / run_weeks / run_months（含 _std / 偏移 / &w）
_DATE_FAMILY = re.compile(r"run_(?:date|day|week|month|days|weeks|months)\b")
_DATE_PH = re.compile(r"\$\{([^{}]+)\}|\{([^{}]+)\}")


class LintFinding(object):
    """一条 lint 结果。"""

    __slots__ = ("code", "level", "line", "message")

    def __init__(self, code, level, line, message):
        self.code = code
        self.level = level          # "error" | "warning"
        self.line = line
        self.message = message

    def as_tuple(self):
        return (self.code, self.level, self.line, self.message)

    def __repr__(self):
        return "LintFinding(%r, %r, %r, %r)" % self.as_tuple()


class LintReport(object):
    """一次 lint 的完整结果。"""

    def __init__(self, findings):
        self.findings = list(findings)
        self.errors = sum(1 for f in self.findings if f.level == "error")
        self.warnings = len(self.findings) - self.errors

    @property
    def ok(self):
        """无 error 级 finding 即通过（W 级不阻断）。"""
        return self.errors == 0

    def codes(self):
        return [f.code for f in self.findings]

    def error_codes(self):
        return [f.code for f in self.findings if f.level == "error"]

    def __repr__(self):
        return "LintReport(errors=%d, warnings=%d, findings=%d)" % (
            self.errors, self.warnings, len(self.findings))


# ---------------------------------------------------------------- 遍历

def _walk(nodes):
    """按声明顺序遍历所有节点（含 loop 体，不展开 loop）。"""
    for n in nodes:
        yield n
        body = getattr(n, "body", None)
        if body:
            for m in _walk(body):
                yield m


def _collect(job):
    segs, loops = [], []
    for n in _walk(job.nodes):
        if isinstance(n, Segment):
            segs.append(n)
        elif isinstance(n, LoopNode):
            loops.append(n)
    return segs, loops


# ---------------------------------------------------------------- 规则

def _rule_sql_dup(segs, out):
    """E_SQL_DUP：重复的 `@sql` 名字（block 名不参与，对齐 mbt 只查 kind=sql）。"""
    seen = set()
    for s in segs:
        if s.name and not s.is_block:
            if s.name in seen:
                out.append(LintFinding(
                    "E_SQL_DUP", "error", s.line,
                    "duplicate @sql name: " + s.name))
            else:
                seen.add(s.name)


def _rule_loop_limit(job, loops, out):
    """E_LOOP_LIMIT：字面量循环（变量为 str 字面量）展开数 > 5000。"""
    varmap = dict((v.name, v) for v in job.var_defs)
    for lp in loops:
        vd = varmap.get(lp.var)
        if vd is None or vd.kind != "str":
            continue                    # 非字面量：运行期才知实例数，不静态判
        parts = [p.strip() for p in str(vd.value).split(lp.sep)]
        n = len([p for p in parts if p])
        if n > _LOOP_DYNAMIC_CAP:
            out.append(LintFinding(
                "E_LOOP_LIMIT", "error", lp.line,
                "loop instances exceed the %d dynamic cap: %s (%d)"
                % (_LOOP_DYNAMIC_CAP, lp.var, n)))


def _rule_parallel_var(job, loops, out):
    """E_PARALLEL_VAR：`parallel_work_id` 引用 `${X}` 但 X 未定义。"""
    names = set(v.name for v in job.var_defs)
    for lp in loops:
        pw = lp.parallel_work_id
        if pw and pw.startswith("${") and pw.endswith("}"):
            ref = pw[2:-1].strip()
            if ref and ref not in names:
                out.append(LintFinding(
                    "E_PARALLEL_VAR", "error", lp.line,
                    "parallel_work_id references undefined variable: " + ref))


def _rule_save_no_write(segs, out):
    """E_SAVE_NO_WRITE：`--@save` 前置到一个无写表语句的 `@block`。"""
    for s in segs:
        saves = getattr(s, "saves", None) or ([s.save] if s.save else [])
        if s.is_block and saves and not writes_of(s.text):
            for _mode, target in saves:
                out.append(LintFinding(
                    "E_SAVE_NO_WRITE", "error", s.line,
                    "--@save attached to a block with no write statement: "
                    + str(target)))


def _rule_order_conflict(segs, out):
    """E_ORDER_CONFLICT：段 k 读表 T、段 k+1 写表 T（数据倒挂）。"""
    reads = [deps_of(s.text) for s in segs]
    writes = [writes_of(s.text) for s in segs]
    for k in range(len(segs) - 1):
        wlow = set(t.lower() for t in writes[k + 1])
        for t in reads[k]:
            if t.lower() in wlow:
                out.append(LintFinding(
                    "E_ORDER_CONFLICT", "error", segs[k].line,
                    "table read at segment %d but written at segment %d: %s"
                    % (k + 1, k + 2, t)))


def _rule_uncovered_dep(segs, out):
    """W_UNCOVERED_DEP：文件内无任何 `--@after` 时，本地不产出的读表视为未覆盖。"""
    if any(s.afters for s in segs):
        return                          # 有 after 链则假定覆盖（精确判定属工程级）
    all_writes = set()
    for s in segs:
        for t in writes_of(s.text):
            all_writes.add(t.lower())
    reported = set()
    for s in segs:
        for t in deps_of(s.text):
            low = t.lower()
            if low not in all_writes and low not in reported:
                reported.add(low)
                out.append(LintFinding(
                    "W_UNCOVERED_DEP", "warning", s.line,
                    "table read but not covered by --@after chain: " + t))


def _rule_check_legacy(segs, out):
    """W_CHECK_LEGACY：v0 legacy `@check <target> <op> <expected>`（弃用）。"""
    for s in segs:
        if getattr(s, "check_mode", None) == "legacy":
            out.append(LintFinding(
                "W_CHECK_LEGACY", "warning", s.line,
                "legacy `@check <target> <op> <expected>` is deprecated; "
                "use `@depgate`/`@resgate`/`@check tb=..`"))


def _rule_dialect_warnings(segs, out, available=None):
    """W_DIALECT_UNSUPPORTED / W_MULTI_DIALECT（SYNTAX §4.12/§6）。

    parser 会把合法形态结构化掉，因此本规则面向原始段文本（如外部 IR）。
    """
    avail = set(available or _DIALECTS)
    for s in segs:
        text = s.text or ""
        found = [normalize_dialect(m.group(1))
                 for m in re.finditer(r"--@dialect\s+([A-Za-z_]\w*)", text)]
        if len(found) > 1:
            out.append(LintFinding(
                "W_MULTI_DIALECT", "warning", s.line,
                "multiple --@dialect declarations in one segment"))
        for d in found:
            if d not in avail:
                out.append(LintFinding(
                    "W_DIALECT_UNSUPPORTED", "warning", s.line,
                    "dialect not in static available set: " + d))


def _rule_dangerous(segs, out):
    """W_DANGEROUS（SYNTAX §6）：危险语句（drop/truncate/delete）。"""
    pat = re.compile(r"\b(?:drop\s+table|truncate\s+table|delete\s+from)\b", re.I)
    for s in segs:
        if pat.search(strip_sql_noise(s.text or "")):
            out.append(LintFinding(
                "W_DANGEROUS", "warning", s.line,
                "potentially destructive statement in segment"))


def _rule_full_table_scan(segs, out):
    """W_FULL_TABLE_SCAN（SYNTAX §6）：`select * from T` 且无 where。"""
    for s in segs:
        clean = strip_sql_noise(s.text or "")
        if re.search(r"\bselect\s+\*\s+from\b", clean, re.I) and not re.search(
                r"\bwhere\b", clean, re.I):
            out.append(LintFinding(
                "W_FULL_TABLE_SCAN", "warning", s.line,
                "select * without where predicate"))


def _rule_missing_annotation(segs, out):
    """W_MISSING_ANNOTATION（SYNTAX §6）：命名写段缺闸门注解。"""
    for s in segs:
        if getattr(s, "name", None) and not getattr(s, "check", False) \
                and writes_of(s.text or ""):
            out.append(LintFinding(
                "W_MISSING_ANNOTATION", "warning", s.line,
                "named write segment without --@check/--@depgate/--@resgate"))


def _rule_dangling_after(segs, out):
    """W_DANGLING_AFTER（SYNTAX §6）：`--@after` 之后无段可吸附。"""
    for s in segs:
        text = s.text or ""
        if "--@after" in text and not strip_sql_noise(text).strip():
            out.append(LintFinding(
                "W_DANGLING_AFTER", "warning", s.line,
                "--@after without a following SQL segment"))


def _rule_loop_dangling(job, segs, loops, out):
    """E_LOOP_DANGLING（SYNTAX §6）：loop 名被引用但无对应 @loop 定义。"""
    defined = set(getattr(lp, "name", "") for lp in loops)
    for s in segs:
        for m in re.finditer(r"--@loop\s+([A-Za-z_]\w*)", s.text or ""):
            if m.group(1) not in defined:
                out.append(LintFinding(
                    "E_LOOP_DANGLING", "error", s.line,
                    "loop referenced but not defined: " + m.group(1)))


def _rule_run_dialect(segs, out):
    """E_RUN_DIALECT（SYNTAX §4.1/§6）：@run 家族后缀不在可用集。"""
    for s in segs:
        for m in re.finditer(r"--@run_([A-Za-z_]\w*)", s.text or ""):
            suf = normalize_dialect(m.group(1))
            if suf not in _DIALECTS:
                out.append(LintFinding(
                    "E_RUN_DIALECT", "error", s.line,
                    "@run_ dialect suffix not available: " + m.group(1)))


def _rule_sink_unknown(segs, out):
    """E_SINK_UNKNOWN（SYNTAX §4.11/§6）：sink 端点未知。

    2026-12-15 对齐 vsql-mbt R197/R201：endpoint 白名单已放宽为结构化
    透传（扩展端点由执行器消费），未知端点不再报 error——本规则降为
    提示性 warning（未知端点可能意味着拼写错误，但不阻断编译）。
    """
    for s in segs:
        for m in re.finditer(r"--@sink\s+([A-Za-z_]\w*)\s*:", s.text or ""):
            if m.group(1).lower() not in _SINK_ENDPOINTS:
                out.append(LintFinding(
                    "W_SINK_UNKNOWN_ENDPOINT", "warning", s.line,
                    "sink endpoint not in known set (passed through to executor): "
                    + m.group(1)))


def _rule_transform_param(segs, out):
    """E_TRANSFORM_PARAM（SYNTAX §4.10/§6）：transform spec 参数非法。"""
    for s in segs:
        for line in (s.text or "").split("\n"):
            m = re.match(r"^\s*--@transform\s+(.*)$", line)
            if not m:
                continue
            try:
                _parse_transform_spec(m.group(1).strip(), s.line, "<lint>")
            except ParseError as e:
                if "E_TRANSFORM_PARAM" in str(e):
                    out.append(LintFinding(
                        "E_TRANSFORM_PARAM", "error", s.line, str(e)))


def _rule_dangling_modifier(segs, out):
    """E_DANGLING_MODIFIER（SYNTAX §6）：修饰符后无段可吸附。"""
    mod = re.compile(r"--@(?:sql|save|check|depgate|resgate|after|transform|sink|dialect)\b")
    for s in segs:
        text = s.text or ""
        if mod.search(text) and not strip_sql_noise(text).strip():
            out.append(LintFinding(
                "E_DANGLING_MODIFIER", "error", s.line,
                "modifier without a following SQL segment"))


def _rule_var_unbound(job, segs, loops, out):
    """W_VAR_UNBOUND（SYNTAX §3/§6）：`${X}` ∉ flow_ctx → 原样透传 + 软提示。

    已定义变量与循环变量（渲染期注入 flow_ctx）不报；转义 `$${X}` / `{{X}}`
    由 refs_of 排除。warning 级不阻断。
    """
    names = set(getattr(v, "name", "") for v in (getattr(job, "var_defs", None) or []))
    names.update(lp.var for lp in loops)
    for s in segs:
        seen = set()
        for name in Runtime.refs_of(s.text or ""):
            if name in names or name in seen:
                continue
            seen.add(name)
            out.append(LintFinding(
                "W_VAR_UNBOUND", "warning", s.line,
                "unbound ${%s} passed through verbatim" % name))


def _rule_endloop_unclosed(segs, out):
    """E_LOOP_UNCLOSED：悬挂 `--@endloop`（解析期未配对、被透传进段正文）。

    与 `--@loop {` 正常配对的 endloop 在解析期已弹栈、不在段正文中，
    故本规则不会误报。SYNTAX §1 / §6。
    """
    for s in segs:
        for off, line in enumerate((s.text or "").split("\n")):
            if "--@endloop" in line:
                out.append(LintFinding(
                    "E_LOOP_UNCLOSED", "error", s.line + off,
                    "dangling --@endloop without matching @loop"))


def _rule_dialect_unknown(segs, out, available=None):
    """W_DIALECT_UNKNOWN（SYNTAX §4.12/§6）：段声明方言不在可用集——软警告。

    `available` 由调用方传入已配置 runtime 集合；缺省为静态注册表，
    因此既有语料不会新增 finding（零回归）。
    """
    avail = set(available or _DIALECTS)
    for s in segs:
        d = getattr(s, "dialect", None)
        if d and d not in avail:
            out.append(LintFinding(
                "W_DIALECT_UNKNOWN", "warning", s.line,
                "dialect not in available set: %s (available: %s)"
                % (d, "|".join(sorted(avail)))))


def _rule_unknown_annotation(segs, out):
    """W_UNKNOWN_ANNOTATION：未知 `--@x`（解析层已原样透传，见 parser）。

    对齐 vsql-mbt 的透传语义：解析不因未知注解失败，但笔误（如 `--@chekc`）
    会在段正文里以注释形态残留——由本规则点名。`@run` 家族按前缀放行。
    """
    for s in segs:
        text = s.text or ""
        for off, line in enumerate(text.split("\n")):
            m = _ANN_RE.match(line)
            if not m:
                continue
            name = m.group(1)
            if name in KNOWN_ANNOTATIONS:
                continue
            if name == "run" or name.startswith("run_"):
                continue
            out.append(LintFinding(
                "W_UNKNOWN_ANNOTATION", "warning", s.line + off,
                "unknown annotation --@%s passed through verbatim: %s"
                % (name, line.strip())))


def _rule_date_without_bind(job, segs, out):
    """W_DATE_WITHOUT_BIND（SYNTAX §3.1/§6）：模板用了 `run_date*` 日期占位符，
    但 `@var` 未显式 `run_date <- run_date`——执行层（strict）将拒绝该模板。"""
    hit = None
    for s in segs:
        for m in _DATE_PH.finditer(s.text or ""):
            if _DATE_FAMILY.match(m.group(1) or m.group(2)):
                hit = s
                break
        if hit is not None:
            break
    if hit is None:
        return
    if any(v.name == "run_date" for v in job.var_defs):
        return                          # 已显式绑定 run_date
    out.append(LintFinding(
        "W_DATE_WITHOUT_BIND", "warning", hit.line,
        "uses run_date* date placeholder without explicit "
        "`run_date <- run_date` binding (execution layer will reject)"))


# ---------------------------------------------------------------- 入口

def lint(job, available_dialects=None):
    """对 Job 跑全部静态规则，返回 `LintReport`（不执行、不渲染）。"""
    segs, loops = _collect(job)
    out = []
    _rule_sql_dup(segs, out)
    _rule_loop_limit(job, loops, out)
    _rule_parallel_var(job, loops, out)
    _rule_save_no_write(segs, out)
    _rule_order_conflict(segs, out)
    _rule_uncovered_dep(segs, out)
    _rule_check_legacy(segs, out)
    _rule_unknown_annotation(segs, out)
    _rule_date_without_bind(job, segs, out)
    _rule_dialect_warnings(segs, out, available_dialects)
    _rule_dangerous(segs, out)
    _rule_full_table_scan(segs, out)
    _rule_missing_annotation(segs, out)
    _rule_dangling_after(segs, out)
    _rule_loop_dangling(job, segs, loops, out)
    _rule_run_dialect(segs, out)
    _rule_sink_unknown(segs, out)
    _rule_transform_param(segs, out)
    _rule_dangling_modifier(segs, out)
    _rule_var_unbound(job, segs, loops, out)
    _rule_endloop_unclosed(segs, out)
    _rule_dialect_unknown(segs, out, available_dialects)
    return LintReport(out)


def lint_with_severity(job, severity, available_dialects=None):
    """带 severity 覆盖的 lint：命中的 code 换成配置的级别，并重算计数。

    `severity` 为 `{code: "error"|"warning"}` 或 `[(code, level), ...]`。
    对齐 vsql-mbt `analyze/lint.mbt::lint_with_severity`。
    """
    report = lint(job, available_dialects)
    if not severity:
        return report
    over = dict(severity.items() if isinstance(severity, dict) else severity)
    if not over:
        return report
    findings = []
    for f in report.findings:
        level = over.get(f.code, f.level)
        if level not in SEVERITY_LEVELS:
            level = f.level
        findings.append(LintFinding(f.code, level, f.line, f.message))
    return LintReport(findings)


def render_lint_text(report):
    """渲染为文本：每行 `E:<line> <CODE> <msg>` / `W:<line> <CODE> <msg>`；空报告为 `ok`。

    对齐 vsql-mbt `analyze/lint.mbt::render_lint_text`。
    """
    if not report.findings:
        return "ok"
    lines = []
    for f in report.findings:
        lines.append("%s:%d %s %s" % (
            "E" if f.level == "error" else "W", f.line, f.code, f.message))
    return "\n".join(lines) + "\n"
