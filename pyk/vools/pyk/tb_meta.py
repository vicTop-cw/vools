# -*- coding: utf-8 -*-
"""tb_meta —— 关键表元数据三层画像（分区 / 列画像 / 枚举）。

真源（只读对照）：D:/work/Clip/Jump/common/tb_meta.py。本模块只保留三层职责：

    probe_partitions  分区覆盖（复用 pyk.tb.get_all_partitions）
    profile_columns   列画像 distinct/null/min/max
    probe_enums       枚举 TopN
    describe_table    一键汇总三段
    get_enums         复用已探测枚举明细

取数统一走 pyk.tb（元数据读取）与 vkit.sql_rows（SQL 执行薄封装），
本模块不另起 SparkSession、不重写 tb.py 已有的元数据读取实现。
表名常量在本模块顶部集中声明，T0.4.2 起由 pyk.configs 可配置覆盖。
"""
from __future__ import absolute_import

import datetime

from . import configs as _configs
from . import tb as _tb
from . import vkit as _vkit

# 四张元数据表模块级常量（不带库名）。值来自 pyk.configs.tb_meta_tables()，
# 可用 PYK_TB_PART_DAILY 等环境变量 / configs 常量覆盖（A4.3）。
_TABLES = _configs.tb_meta_tables()
T_PART = _TABLES["part"]
T_RULE = _TABLES["rule"]
T_COL = _TABLES["col"]
T_ENUM = _TABLES["enum"]

DS_KEYS = ("ds", "dt", "date", "p_date")
DEFAULT_ENUM_MAX = 50
DEFAULT_TOP_N = 50

__all__ = ["probe_partitions", "profile_columns", "probe_enums",
           "describe_table", "get_enums"]


def _today():
    return datetime.datetime.now().strftime("%Y%m%d")


def _parse_spec(spec):
    """'ds=20261101/region=cn' -> {'ds': '20261101', 'region': 'cn'}。"""
    out = {}
    for kv in str(spec or "").split("/"):
        if "=" in kv:
            k, v = kv.split("=", 1)
            out[k.strip().lower()] = v.strip()
    return out


def _norm_ds(value):
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    return digits if len(digits) == 8 else ""


def _last_day(ds):
    """月末分区选择（真源 _last_day 语义，纯 stdlib）。"""
    d = datetime.datetime.strptime(str(ds), "%Y%m%d")
    nxt = (d.replace(day=28) + datetime.timedelta(days=4)).replace(day=1)
    return (nxt - datetime.timedelta(days=1)).strftime("%Y%m%d")


def _pick_part(specs, selector="latest", run_date="", fixed_ds=""):
    """从分区规格列表里按 selector 选一个；返回 (spec, ds)。"""
    items = [(s, _norm_ds(_parse_spec(s).get("ds", ""))) for s in specs]
    if selector == "fixed" and fixed_ds:
        for spec, ds in items:
            if ds == str(fixed_ds):
                return spec, ds
        return None, ""
    if selector == "month_end":
        ends = [(s, d) for s, d in items
                if d and d == _last_day(d) and (not run_date or d <= str(run_date))]
        if not ends:
            ends = [(s, d) for s, d in items if d and d == _last_day(d)]
        return max(ends, key=lambda x: x[1]) if ends else (None, "")
    if selector == "previous":
        vals = sorted([(s, d) for s, d in items if d],
                      key=lambda x: x[1], reverse=True)
        return vals[1] if len(vals) > 1 else (None, "")
    vals = sorted([(s, d) for s, d in items if d], key=lambda x: x[1])
    if vals:
        return vals[-1]
    return (specs[-1] if specs else None), ""


def _where(part_spec):
    return (" where " + part_spec) if part_spec else ""


def probe_partitions(db, tb, ds="", selector="latest", fixed_ds="",
                     count=False, metric_col=""):
    """分区覆盖探测。

    ds/selector/fixed_ds 与真源 probe 对齐；分区清单直接复用 tb.get_all_partitions，
    row_cnt 通过 vkit.sql_rows 取，不重写 SHOW PARTITIONS / count 拼装。
    """
    rec = {"db_name": db, "tb_name": tb, "if_full_tb": 1,
           "has_ds_part": 0, "part_cols": "", "part_spec": "", "part_ds": "",
           "row_cnt": None, "src": "hms", "err": ""}
    full = ("%s.%s" % (db, tb)) if "." not in str(tb) else str(tb)
    try:
        specs = _tb.get_all_partitions(full, order_desc=True, db_name=db)
    except Exception as e:
        specs = []
        rec["err"] = str(e).splitlines()[-1][:180]
    specs = [str(s) for s in (specs or []) if str(s).strip()]
    if specs:
        rec["if_full_tb"] = 0
        keys = sorted(_parse_spec(specs[0]).keys())
        rec["part_cols"] = ",".join(keys)
        rec["has_ds_part"] = 1 if any(k in DS_KEYS for k in keys) else 0
    spec, part_ds = _pick_part(specs, selector, ds, fixed_ds)
    if not spec:
        if not rec["err"]:
            rec["err"] = "无匹配分区(selector=%s)" % selector
        return rec
    rec["part_spec"] = spec
    rec["part_ds"] = part_ds
    if count or metric_col:
        expr = ("count(distinct %s)" % metric_col) if metric_col else "count(1)"
        sql = "select %s n from %s%s" % (expr, full, _where(spec))
        try:
            rows = _vkit.sql_rows(sql)
            rec["row_cnt"] = rows[0].get("n") if rows else None
            rec["src"] = "count"
        except Exception as e:
            rec["err"] = str(e).splitlines()[-1][:180]
            rec["src"] = "err"
    return rec


def profile_columns(db, tb, cols=None, run_date="", part_spec="",
                    enum_max=DEFAULT_ENUM_MAX, chunk=40):
    """列画像：每列 distinct/null/min/max；distinct<=enum_max 标记为可枚举列。"""
    full = ("%s.%s" % (db, tb)) if "." not in str(tb) else str(tb)
    ds = str(run_date or _today())
    if not part_spec:
        part = probe_partitions(db, tb, ds=ds)
        if part.get("err"):
            return {"ok": False, "err": part["err"], "cols": {}, "enum_cols": []}
        part_spec = part.get("part_spec") or ""
    try:
        all_cols = list(_tb.getCols(tb, col_name_only=True,
                                    return_df=False, db_name=db))
    except Exception as e:
        return {"ok": False, "err": "读表结构失败: " + str(e).splitlines()[-1][:160],
                "cols": {}, "enum_cols": []}
    targets = [str(c) for c in (cols or all_cols)]
    targets = [c for c in targets if c in [str(x) for x in all_cols]]
    where = _where(part_spec)
    out, enum_cols = {}, []
    for start in range(0, len(targets), chunk):
        part = targets[start:start + chunk]
        exprs = ["count(1) n"]
        for c in part:
            exprs.append("count(distinct `%s`) d_%s" % (c, c))
            exprs.append("sum(case when `%s` is null then 1 else 0 end) null_%s"
                         % (c, c))
            exprs.append("min(`%s`) min_%s" % (c, c))
            exprs.append("max(`%s`) max_%s" % (c, c))
        sql = "select %s from %s%s" % (",".join(exprs), full, where)
        try:
            rows = _vkit.sql_rows(sql)
        except Exception as e:
            return {"ok": False, "err": str(e).splitlines()[-1][:180],
                    "cols": out, "enum_cols": enum_cols}
        if not rows:
            continue
        rec = rows[0]
        for c in part:
            distinct = rec.get("d_%s" % c)
            is_enum = 0
            if distinct is not None:
                try:
                    is_enum = 1 if 0 < int(distinct) <= int(enum_max) else 0
                except (TypeError, ValueError):
                    is_enum = 0
            out[c] = {
                "distinct_cnt": distinct,
                "null_cnt": rec.get("null_%s" % c),
                "min_v": rec.get("min_%s" % c),
                "max_v": rec.get("max_%s" % c),
                "is_enum": is_enum,
            }
            if is_enum:
                enum_cols.append(c)
    if not out:
        return {"ok": False, "err": "表不存在或无可用字段",
                "cols": {}, "enum_cols": []}
    return {"ok": True, "src": "scan", "cols": len(out),
            "details": out, "enum_cols": enum_cols}


def probe_enums(db, tb, cols, top_n=DEFAULT_TOP_N, run_date="", part_spec=""):
    """枚举明细：每列 group by 取 TopN（结果按列聚合，不落库，写库交给调用方）。"""
    full = ("%s.%s" % (db, tb)) if "." not in str(tb) else str(tb)
    ds = str(run_date or _today())
    if not part_spec:
        part = probe_partitions(db, tb, ds=ds)
        if part.get("err"):
            return {"ok": False, "err": part["err"], "cols": {}}
        part_spec = part.get("part_spec") or ""
    where = _where(part_spec)
    details = {}
    for c in cols or []:
        expr = "coalesce(cast(`%s` as string),'__NULL__')" % c
        sql = ("select %s v, count(1) n from %s%s group by %s "
               "order by n desc limit %d" % (expr, full, where, expr, int(top_n)))
        try:
            rows = _vkit.sql_rows(sql)
        except Exception as e:
            details[str(c)] = {"err": str(e).splitlines()[-1][:120]}
            continue
        details[str(c)] = [{"v": r.get("v"), "n": r.get("n")} for r in rows]
    return {"ok": True, "rows": sum(len(v) for v in details.values()
                                    if isinstance(v, list)), "cols": details}


def describe_table(db, tb, ds="", enum_max=DEFAULT_ENUM_MAX,
                   top_n=DEFAULT_TOP_N, cols=None):
    """未知表一键画像：part / profile / enums 三段结构（A4.1）。"""
    run_date = str(ds or _today())
    part = probe_partitions(db, tb, ds=run_date, count=True)
    if part.get("err"):
        return {"ok": False, "part": part, "profile": {}, "enums": {},
                "err": part["err"]}
    prof = profile_columns(db, tb, cols=cols, run_date=run_date,
                           part_spec=part.get("part_spec") or "",
                           enum_max=enum_max)
    enums = {}
    if prof.get("ok") and prof.get("enum_cols"):
        enums = probe_enums(db, tb, prof["enum_cols"], top_n=top_n,
                            run_date=run_date,
                            part_spec=part.get("part_spec") or "")
        enums = enums.get("cols", {})
    return {"ok": bool(prof.get("ok")), "part": part,
            "profile": prof, "enums": enums}


def get_enums(db, tb, col, ds="", top_n=200):
    """复用已探测的枚举明细（按列返回 TopN 列表）。"""
    part = probe_partitions(db, tb, ds=str(ds or _today()))
    if part.get("err"):
        return []
    enums = probe_enums(db, tb, [col], top_n=top_n,
                        run_date=str(ds or _today()),
                        part_spec=part.get("part_spec") or "")
    value = enums.get("cols", {}).get(col, [])
    return value if isinstance(value, list) else []
