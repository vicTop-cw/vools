# -*- coding: utf-8 -*-
"""vools.pyk.tprobe —— 表探针（Clip 真源 ``common/tprobe.py`` core 落位）。

对表做「存在性/DDL → 分区形态 → 抽样 → 含义猜测 → 字段画像/主键/枚举/关联」
五步探测，产出六列式结果行（step/table/ds/metric/value/detail），可落 CSV 发邮件。

与真源的差异（有意为之，均不改变行为）：
- 真源顶层 ``import vkit`` / ``from vkit import ...`` 改为**函数内惰性**
  ``from vools.pyk import vkit``——import 本模块不拉 pyspark，pyk 保持零依赖定位；
- ``vools.vicspark`` / ``vools.get_all_partitions`` / ``vools.vTb`` 同样函数内惰性取用；
- ``email_table`` 参数化：``probe_to_csv`` / ``probe_many`` 的邮件目标表可配置
  （默认沿用真源值 vic_email1），落到 vkit.finish(email_table=...)。
"""
import datetime
import json
import re

__all__ = [
    "COLS", "TB_TOKENS", "COL_HINTS", "SYS_HINTS",
    "guess_meaning", "step_exists", "classify", "probe",
    "probe_to_csv", "probe_many",
]

COLS = ["step", "table", "ds", "metric", "value", "detail"]

# ---------------------------------------------------------------- 语义规则库

# 表名前缀/片段 → 含义
TB_TOKENS = [
    ("tm_", "贴源/贴源增量（tm 前缀）"),
    ("ods_", "ODS 贴源层"),
    ("dcn", "日切快照（dcn 后缀）"),
    ("increment", "增量"),
    ("daily", "日更"),
    ("snapshot", "快照"),
    ("dwd", "明细层"),
    ("dws", "汇总层"),
    ("vic_", "个人工作库产物"),
    ("cindy_", "业务集市（cindy 库）"),
    ("funnel", "漏斗"),
    ("prime", "prime 用户/会员"),
    ("loan", "借据/贷款"),
    ("account", "账户"),
    ("agreement", "协议"),
    ("engine", "引擎"),
    ("journey", "用户旅程事件流"),
    ("mem_", "会员/用户维度"),
    ("app_", "申请/APP"),
]

# 字段名（整列名或片段）→ 含义
COL_HINTS = [
    ("acct_no", "账户号（关账户的主键候选）"),
    ("app_no", "申请号（关申请的主键候选）"),
    ("loan_no", "借据号"),
    ("agreement_no", "协议号"),
    ("mpc_uid", "用户唯一 id（实名用户，19 位）"),
    ("uid", "用户标识"),
    ("id_no", "证件号"),
    ("phone", "手机号"),
    ("cust", "客户"),
    ("chan", "渠道"),
    ("source", "来源"),
    ("platform", "平台"),
    ("product", "产品"),
    ("status", "状态"),
    ("state", "状态"),
    ("flag", "标志位"),
    ("if_", "布尔标志"),
    ("amt", "金额"),
    ("bal", "余额"),
    ("rate", "利率/费率"),
    ("cnt", "数量"),
    ("qty", "数量"),
    ("due", "应还/到期"),
    ("dpd", "逾期天数"),
    ("overdue", "逾期"),
    ("setup_date", "开户/建立日期"),
    ("create", "创建"),
    ("update", "更新"),
    ("ds", "分区日"),
    ("dt", "日期"),
    ("tm", "时间"),
    ("jason", "JSON"),
    ("json", "JSON 字段"),
    ("ext", "扩展字段"),
    ("block", "块/冻结"),
    ("limit", "额度"),
    ("principal", "本金"),
    ("interest", "利息"),
    ("fee", "费用"),
    ("risk", "风险"),
    ("prime", "prime 标识"),
    ("whitelist", "白名单"),
]

# 常见系统/渠道词
SYS_HINTS = {
    "icrcmidaps": "ICRCMIDAPS 系统（APP/申请域）",
    "icbsmid": "ICBSMID 系统（账务域）",
    "inycps": "INYCPS 系统（支付/放款域）",
    "nycindy": "NYCINDY 业务库",
    "idwlt": "IDWLT 数据仓库",
    "ccpd": "CCPD 贴源库",
    "rpd": "RPD 贴源库",
}


def guess_meaning(tb, cols):
    """表名 + 字段名规则匹配，返回 (表级猜测, 字段级猜测列表)。"""
    low_tb = tb.split(".")[-1].lower()
    tb_tags = [desc for k, desc in TB_TOKENS if k in low_tb]
    for k, desc in SYS_HINTS.items():
        if k in low_tb:
            tb_tags.append(desc)
    col_tags = []
    for c in cols:
        lc = str(c).lower()
        for k, desc in COL_HINTS:
            if lc == k or lc.endswith("_" + k) or lc.startswith(k + "_") or k in lc:
                col_tags.append((c, desc))
                break
    return (", ".join(tb_tags) or "未命中规则", col_tags)


# ---------------------------------------------------------------- 基础查询

def _spark():
    """惰性取 vools.vicspark（不硬 import pyspark）。"""
    try:
        import vools
    except Exception:
        return None
    return getattr(vools, "vicspark", None)


def _q(sql, limit_rows=None):
    """执行并返回 list[dict]；异常抛出由调用方决定。"""
    from vools.pyk.vkit import sql_rows
    rs = sql_rows(sql)
    return rs[:limit_rows] if limit_rows else rs


def _cell(v, n=180):
    s = "" if v is None else str(v)
    s = s.replace("\n", " ").replace("\r", " ")
    return s[:n]


# ---------------------------------------------------------------- 第 1 步：存在性 + DDL

def step_exists(tb):
    """表存在性 + DDL + location（错误不抛，落 out['err']）。"""
    from vools.pyk.vkit import full_table
    ft = full_table(tb)
    out = {"exists": False, "ddl": "", "err": "", "location": ""}
    try:
        rs = _q("show create table %s" % ft, 1)
        ddl = ""
        if rs:
            ddl = list(rs[0].values())[0] if isinstance(rs[0], dict) else str(rs[0])
        if not ddl or "CREATE TABLE" not in ddl.upper():
            out["err"] = "show create table 无返回（无权限或表不存在）"
            return out
        out["ddl"] = ddl
        out["exists"] = True
        try:
            import vools
            out["location"] = vools.vTb(ft).location or ""
        except Exception:
            pass
    except Exception as e:
        out["err"] = str(e).replace("\n", " ")[:200]
    return out


def _parse_cols(ddl):
    """从 DDL 文本解析 (业务列列表, 分区列列表)；解析失败返回 ([], [])。"""
    body = ddl
    m = re.search(r"\(", body)
    if not m:
        return [], []
    depth = 0
    end = None
    for i in range(m.start(), len(body)):
        if body[i] == "(":
            depth += 1
        elif body[i] == ")":
            depth -= 1
            if depth == 0:
                end = i
                break
    inner = body[m.start() + 1: end] if end else ""
    parts = []
    depth = 0
    cur = ""
    for ch in inner:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        parts.append(cur)
    cols = []
    for p in parts:
        toks = p.strip().split()
        if len(toks) >= 2 and toks[0] not in ("PRIMARY", "CONSTRAINT", "COMMENT", "ROW"):
            cols.append(toks[0].strip("`"))
    pcols = []
    pm = re.search(r"PARTITIONED BY\s*\(([^)]*)\)", body, re.I)
    if pm:
        for p in pm.group(1).split(","):
            toks = p.strip().split()
            if toks:
                pcols.append(toks[0].strip("`"))
    return cols, pcols


# ---------------------------------------------------------------- 第 2/3 步：分区与抽样

def _all_partitions(tb, pcols):
    """返回 [(partition_field_string, ds_value)], 按分区倒序。"""
    from vools.pyk.vkit import full_table
    ft = full_table(tb)
    import vools
    df = vools.get_all_partitions(ft, order_desc=True)
    rs = [r.asDict() for r in df.collect()]
    out = []
    for r in rs:
        pstr = str(r.get("partition") or "")
        vals = []
        for kv in pstr.split("/"):
            if "=" in kv:
                vals.append(kv.split("=", 1)[1])
        ds_val = vals[0] if vals else "-"
        out.append((pstr, ds_val))
    return out


def _where_of(pstr):
    conds = []
    for kv in str(pstr).split("/"):
        if "=" in kv:
            k, v = kv.split("=", 1)
            conds.append("%s='%s'" % (k.strip(), v.replace("'", "''")))
    return " and ".join(conds)


def _count(tb, pstr):
    from vools.pyk.vkit import full_table
    ft = full_table(tb)
    w = _where_of(pstr)
    rs = _q("select count(1) as c from %s where %s" % (ft, w), 1)
    return int(rs[0].get("c") or 0) if rs else 0


def _sample(tb, where, n, seed=20261105):
    """随机抽样 n 行：`order by rand`；分区极大时降级为首批 n 行。"""
    from vools.pyk.vkit import full_table
    ft = full_table(tb)
    base = "select * from %s" % ft
    if where:
        base += " where " + where
    try:
        return _q("%s order by rand(%d) limit %d" % (base, seed, n), n)
    except Exception:
        return _q("%s limit %d" % (base, n), n)


def classify(counts):
    """根据逐分区行数序列判断表的形态。counts 按 ds 升序。"""
    if not counts:
        return "无分区（整表单文件）"
    n = len(counts)
    med = sorted(counts)[n // 2]
    if med == 0:
        return "异常：存在 0 行分区"
    inc = [counts[i + 1] - counts[i] for i in range(n - 1)]
    mono = sum(1 for x in inc if x >= 0) / float(len(inc)) if inc else 1.0
    growth = float(counts[-1]) / float(counts[0]) if counts[0] else 0.0
    flat = max(counts) / float(min(counts)) if min(counts) else 0.0
    if flat <= 1.05:
        return "固定表（各分区行数基本一致）"
    if mono >= 0.9 and growth >= 1.5:
        return "全量快照（日更全量，逐日累积）"
    if mono >= 0.9:
        return "缓增全量（增量稳定累加）"
    if mono <= 0.5:
        return "分区增量表（各分区独立）"
    return "混合型（需人工复核）"


# ---------------------------------------------------------------- 第 5 步：字段画像 / 主键 / 枚举

def _profile(tb, pstr, cols, pcols, n):
    from vools.pyk.vkit import full_table
    ft = full_table(tb)
    w = _where_of(pstr) if pstr else ""
    sub = "select * from %s%s limit %d" % (ft, (" where " + w) if w else "", n)
    targets = [c for c in cols if c not in pcols]
    rows = []
    cnt = 0
    try:
        rs = _q("select count(1) as c from (%s) t" % sub, 1)
        cnt = int(rs[0].get("c") or 0) if rs else 0
    except Exception:
        pass
    for c in targets:
        sql = ("select count(1) as cnt, count(%s) as nn, approx_count_distinct(%s) as nd, "
               "max(length(cast(%s as string))) as mx, min(length(cast(%s as string))) as mn "
               "from (%s) t") % (c, c, c, c, sub)
        try:
            r = _q(sql, 1)[0]
            rows.append(r)
        except Exception as e:
            rows.append({"cnt": cnt, "nn": 0, "nd": 0, "mx": 0, "mn": 0,
                         "err": str(e)[:120]})
    return cnt, rows, targets


# ---------------------------------------------------------------- 主流程

def _short(r, n=120):
    out = {}
    for k, v in (r or {}).items():
        out[str(k)] = _cell(v, n)
    return out


def _even_pick(lst, k):
    """等距抽 k 个（保留首尾），避免超大表逐分区 count。"""
    if len(lst) <= k:
        return lst
    step = float(len(lst) - 1) / (k - 1)
    ix = sorted(set(int(round(i * step)) for i in range(k)))
    return [lst[i] for i in ix]


def dd(v):
    """值列统一成可读字符串。"""
    return "-" if v is None else str(v)


def _enum_rows(tb, pstr, ds_val, cols, prof, max_cols=25, max_vals=30):
    """对低基数列真正取枚举值（值 = 出现次数），只查最新分区。"""
    from vools.pyk.vkit import full_table
    out = []
    used = 0
    short = tb.split(".")[-1]
    for c, p in zip(cols, prof):
        nd = p.get("nd") or 0
        if not nd or nd > 30:
            continue
        used += 1
        if used > max_cols:
            break
        try:
            sql = ("select cast(%s as string) as v, count(1) as cnt from %s%s "
                   "group by 1 order by cnt desc limit %d") % (
                c, full_table(tb), (" where " + pstr) if pstr else "", max_vals)
            rs = _q(sql, max_vals)
            for r in rs:
                out.append(["6_enum", short, ds_val or "ALL", "val:" + c,
                            "%s = %s" % (dd(r.get("v")), dd(r.get("cnt"))),
                            "n=%s" % len(rs)])
        except Exception as ex:
            out.append(["6_enum", short, ds_val or "ALL", "enum_err:" + c, "-", _cell(ex, 120)])
    return out


def probe(tb, sample_per_part=10, last_parts=3, max_parts=120, profile_n=20000,
          join_targets=None, deep=True):
    """返回 (rows, meta)。rows 为六列式，可直接 write_rows / finish。"""
    from vools.pyk.vkit import full_table
    t0 = datetime.datetime.now()
    rows = []
    meta = {"table": full_table(tb), "ok": False, "steps": [],
            "started": t0.strftime("%Y-%m-%d %H:%M:%S")}

    # ---- 第 1 步
    e = step_exists(tb)
    meta["exists"] = e["exists"]
    meta["ddl"] = e["ddl"]
    meta["location"] = e.get("location")
    rows.append(["1_exists", tb.split(".")[-1], "-", "exists",
                 "Y" if e["exists"] else "N",
                 _cell(e["err"] or ("location=" + (e.get("location") or "")), 200)])
    if not e["exists"]:
        meta["steps"] = ["1_exists"]
        meta["elapsed_s"] = int((datetime.datetime.now() - t0).total_seconds())
        return rows, meta

    cols, pcols = _parse_cols(e["ddl"])
    if not cols:
        try:
            import vools
            vt = vools.vTb(full_table(tb))
            cols = [str(c) for c in vt.cols]
            pcols = [str(c) for c in (vt.colsOfPartition or [])]
        except Exception:
            pass
    rows.append(["1_exists", tb.split(".")[-1], "-", "cols", len(cols),
                 ",".join(cols[:40])])
    rows.append(["1_exists", tb.split(".")[-1], "-", "partition_cols", len(pcols),
                 ",".join(pcols)])
    rows.append(["1_exists", tb.split(".")[-1], "-", "full_name", meta["table"], ""])
    ddl_flat = " ".join([x.strip() for x in (e["ddl"] or "").splitlines() if x.strip()])
    rows.append(["1_exists", tb.split(".")[-1], "-", "ddl", ddl_flat[:20000], ""])

    # ---- 第 3 步：分区与形态（先算，后抽样要用最新分区）
    parts = []            # [(ds_value, partition_string, rows)]
    n_all_parts = 0
    if pcols:
        try:
            allp = _all_partitions(tb, pcols)
            n_all_parts = len(allp)
            picked = allp if n_all_parts <= max_parts else _even_pick(allp, max_parts)
            for pstr, ds_val in picked:
                parts.append((ds_val, pstr, _count(tb, pstr)))
        except Exception as ex:
            rows.append(["3_shape", tb.split(".")[-1], "-", "part_err", "-", _cell(ex, 180)])
    ordered = sorted(parts, key=lambda x: str(x[0]))
    shape = classify([c for _, _, c in ordered])
    med = sorted([c for _, _, c in parts])[len(parts) // 2] if parts else 0
    rows.append(["3_shape", tb.split(".")[-1], "-", "n_partitions", n_all_parts, ""])
    rows.append(["3_shape", tb.split(".")[-1], "-", "shape", shape,
                 "median=%s counted_parts=%s" % (med, len(parts))])
    for ds_val, _pstr, c in ordered:
        rows.append(["3_shape", tb.split(".")[-1], ds_val, "rows", c, ""])

    # ---- 第 2 步：抽样
    if pcols and parts:
        picks = ordered[-last_parts:]
        for ds_val, pstr, _c in picks:
            for i, r in enumerate(_sample(tb, _where_of(pstr), sample_per_part)):
                rows.append(["2_sample", tb.split(".")[-1], ds_val, "sample",
                             json.dumps(_short(r), ensure_ascii=False), "i=%d" % i])
    else:
        for i, r in enumerate(_sample(tb, "", sample_per_part * 10)):
            rows.append(["2_sample", tb.split(".")[-1], "ALL", "sample",
                         json.dumps(_short(r), ensure_ascii=False), "i=%d" % i])

    # ---- 第 4 步：含义猜测
    tb_guess, col_guess = guess_meaning(tb, cols)
    rows.append(["4_meaning", tb.split(".")[-1], "-", "table_guess", tb_guess,
                 "rules=table_tokens+sys_tokens"])
    for c, d in col_guess[:60]:
        rows.append(["4_meaning", tb.split(".")[-1], "-", "col:" + c, d, ""])

    # ---- 第 5 步：字段画像 / 主键 / 枚举 / 关联
    latest = None
    if parts:
        latest = ordered[-1][0]
    pstr = ""
    if latest and "ds" in [x.lower() for x in pcols]:
        pstr = "ds='%s'" % latest
    try:
        cnt, prof, targets = _profile(tb, pstr, cols, pcols, profile_n)
        rows.append(["5_profile", tb.split(".")[-1], latest or "ALL", "sample_rows", cnt,
                     "profile_n=%s" % profile_n])
        for c, p in zip(targets, prof):
            nd = p.get("nd") or 0
            rows.append(["5_profile", tb.split(".")[-1], latest or "ALL", "col:" + c,
                         dd(nd), "nn=%s len=%s~%s" % (p.get("nn"), p.get("mn"), p.get("mx"))])
            if cnt and nd >= cnt * 0.98 and (p.get("nn") or 0) >= cnt * 0.98:
                rows.append(["5_pk", tb.split(".")[-1], latest or "ALL", "pk_candidate", c,
                             "uniq_ratio=%.3f" % (float(nd) / float(cnt))])
            if nd and nd <= 30:
                rows.append(["5_enum", tb.split(".")[-1], latest or "ALL", "enum:" + c,
                             dd(nd), "n_distinct<=30, 可用 group by 取全量枚举"])
        rows.extend(_enum_rows(tb, pstr, latest, targets, prof))
    except Exception as ex:
        rows.append(["5_profile", tb.split(".")[-1], "-", "profile_err", "-", _cell(ex, 180)])

    if join_targets and deep:
        for c in cols:
            lc = c.lower()
            if not (lc.endswith("_uid") or lc.endswith("_no") or lc.endswith("_id")):
                continue
            for tgt, tcol in join_targets:
                try:
                    w = pstr or ""
                    sql = ("select count(1) as n, "
                           "sum(case when t.k is null then 1 else 0 end) as miss "
                           "from (select %s as k from %s%s limit %d) s "
                           "left join (select %s as k from %s) t on s.k = t.k") % (
                        c, full_table(tb), (" where " + w) if w else "", profile_n,
                        tcol, full_table(tgt))
                    r = _q(sql, 1)[0]
                    n, miss = int(r.get("n") or 0), int(r.get("miss") or 0)
                    rows.append(["5_join", tb.split(".")[-1], latest or "ALL",
                                 "fk:%s->%s" % (c, tgt),
                                 "%.3f" % (1.0 - float(miss) / n if n else 0),
                                 "hit_rate, n=%s" % n])
                except Exception as ex:
                    rows.append(["5_join", tb.split(".")[-1], "-", "join_err:" + tgt,
                                 "-", _cell(ex, 120)])

    meta["ok"] = True
    meta["steps"] = ["1_exists", "2_sample", "3_shape", "4_meaning", "5_profile"]
    meta["elapsed_s"] = int((datetime.datetime.now() - t0).total_seconds())
    return rows, meta


# ---------------------------------------------------------------- 收尾封装

def probe_to_csv(tb, task, ds, note="", email_table="vic_email1", **kw):
    """探针 + 落 CSV + 发邮件，返回 res（供任务 result 直接用）。"""
    from vools.pyk import vkit
    rows, meta = probe(tb, **kw)
    res = {"ok": True, "table": meta.get("table"), "exists": meta.get("exists"),
           "steps": meta.get("steps"), "elapsed_s": meta.get("elapsed_s")}
    if meta.get("ddl"):
        res["ddl_len"] = len(meta["ddl"])
    res = vkit.finish(res, rows, COLS, task=task, ds=ds, note=note,
                      email_table=email_table)
    res["probe"] = meta.get("steps")
    return res


def probe_many(tables, task, ds, note="", email_table="vic_email1", **kw):
    """一次探多张表，共用一份 CSV。"""
    from vools.pyk import vkit
    rows, metas = [], []
    for tb in tables:
        r, m = probe(tb, **kw)
        rows.extend(r)
        metas.append(m)
    res = {"ok": True, "tables": len(tables),
           "exists": sum(1 for m in metas if m.get("exists"))}
    res = vkit.finish(res, rows, COLS, task=task, ds=ds, note=note,
                      email_table=email_table)
    return res
