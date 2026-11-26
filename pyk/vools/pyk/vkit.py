# -*- coding: utf-8 -*-
"""vools.pyk.vkit — 生产任务通用工具（Python 3.6 / Spark 2.4.3）。

2026-11-24 W3 融入（计划 §3-W3）：真源为 Clip 侧 vkit.py（398 行，只读；
真源路径登记在 fist-mbt 计划 §1.2，本文件不落真源路径字面量——A3.3），
搬迁至 pyk，去 Clip 路径耦合：

- SHARE_DIR 走 ``vools.pyk.configs.share_dir()``（env PYK_SHARE_DIR 优先、
  中性默认 file:///tmp/vools_share），并保留 Clip 现状的 VPF_SHARE
  环境变量优先级；模块内不落生产路径字面量（A3.3）。
- 对 vools 的依赖全部显式 ``import vools``（真源已是函数内显式 import，
  保持并注释；无 ``from vools import *`` 式隐式依赖）。
- toCsv：经查 pyk.df 无重叠实现（无 toCsv/to_csv），保留 df_toCsv 与
  DataFrame monkey-patch（无 pyspark 时 try/except 静默跳过）。
- ds/ds_add：core 无等价助手，保留纯 stdlib 实现，不包装。
- ds_range/ds_last：区间计算改调 core 的 ``vools.datetime.get_date_range``
  （函数内惰性导入；实测 vools.datetime 在 py3.6 可正常 import，早期「含
  f-string 不可 py3.6 导入」的判断已过时并修正）。因 get_date_range 对
  start>end 会自动升序返回非空，ds_range 保留守卫以维持原闭区间语义
  （start>end 返回空列表）；vools.datetime 不可用时回退纯 stdlib 实现。

用法（.task 的 SQL_CONTENT 内）::

    from vools import *
    from vools.pyk import vkit as vkit

    TASK = "p3_xxx_1105"
    DS   = "20261105"
    COLS = ["step", "table", "ds", "metric", "value", "detail"]
    rows = []
    res  = {"ok": False}
    STEPS = [
        ("profile", "select ds, count(1) as cnt from t where ds >= '20261025'", None),
        ("part_time", "", lambda r: None),      # 需要自定义映射时给函数
    ]
    vkit.run_sql_steps(res, rows, STEPS, COLS)
    vkit.finish(res, rows, COLS, task=TASK, ds=DS, note="...")
    result = res

兼容性：所有代码 py3.6 可用；不用 f-string，不用 dataclass。

口径约定（与 AGENTS.md 一致）：
- 只追溯到 ODS 表：核对上游只看 ODS 层分区与分区更新时间，不继续往业务表上游追。
- 分区更新时间 = 分区目录的 HDFS mtime（UTC），比 `count(*)` 更能区分「分区在但没写完」。
"""

import csv
import datetime
import os
import re
import traceback

from vools.pyk.configs import share_dir as _configs_share_dir

# ==================== 配置区 ====================
# SHARE_DIR 优先级：VPF_SHARE（Clip 现状环境变量）> PYK_SHARE_DIR / configs
# （中性默认，无生产路径字面量，A3.3）。
SHARE_DIR = os.environ.get("VPF_SHARE") or _configs_share_dir()
PANDAS_LIMIT = 300000          # 行数不超过它就走 toPandas（更快）；超过走 toLocalIterator 流式写
CSV_ENCODING = "utf-8-sig"     # Excel 直接双击不乱码
DEFAULT_EMAIL = "vic_email1"
# =================================================


__all__ = [
    "SHARE_DIR", "toCsv", "df_toCsv", "write_rows", "share", "ensure_dir",
    "sql_rows", "run_sql_steps", "mail_csv", "finish",
    "run_ds", "ds", "ds_add", "ds_range", "ds_last",
    "full_table", "location", "latest_partitions", "partition_update_time",
    "part_times", "ods_update_rows",
]


# ---------------------------------------------------------------- 路径 / CSV

def share(name):
    """把文件名或相对路径落到共享目录；已是绝对路径则原样返回。"""
    if not name:
        raise ValueError("vkit.share: name 为空")
    s = str(name)
    if s.startswith("//") or s.startswith("/mnt") or s.startswith("file://"):
        return s
    if re.match(r"^[A-Za-z]:", s) or s.startswith("\\\\"):
        return s
    return os.path.join(SHARE_DIR, s)


def ensure_dir(path):
    """确保父目录存在（共享目录一般已存在，这里只兜底）。"""
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        try:
            os.makedirs(d)
        except Exception:
            pass
    return path


def write_rows(rows, cols, path, encoding=CSV_ENCODING, atomic=True):
    """rows -> 单文件 CSV。先写 .tmp 再 rename，避免半截文件被下游读到。

    返回 (最终路径, 行数)。
    """
    path = ensure_dir(path)
    tmp = path + ".tmp" if atomic else path
    n = 0
    with open(tmp, "w", encoding=encoding, newline="") as f:
        w = csv.writer(f)
        if cols:
            w.writerow(list(cols))
        for r in rows:
            w.writerow(list(r))
            n += 1
    if atomic:
        if os.path.exists(path):
            try:
                os.remove(path)
            except Exception:
                pass
        os.rename(tmp, path)
    return path, n


def df_toCsv(df, name=None, path=None, cols=None, index=False, max_rows=None,
             limit_pandas=PANDAS_LIMIT, encoding=CSV_ENCODING):
    """Spark DataFrame -> 单文件 CSV，返回 (路径, 行数)。

    与 vools 的 DataFrame.to_csv 区别：那个用 df.write.csv 落 **目录**（part-* 多文件），
    下游取数还要再拼；这里直接产出**一个** .csv，且行数可控。
    """
    target = share(path if path else name)
    if not target.lower().endswith(".csv"):
        target += ".csv"
    d = df.select(*cols) if cols else df

    cnt = None
    try:
        cnt = d.count()
    except Exception:
        cnt = None
    if max_rows and cnt is not None and cnt > max_rows:
        d = d.limit(max_rows)
        cnt = max_rows

    header = list(d.columns)

    if cnt is not None and cnt <= limit_pandas:
        pdf = d.toPandas()
        target = ensure_dir(target)
        pdf.to_csv(target, index=index, encoding=encoding)
        return target, int(len(pdf))

    # 大结果：逐行流式写，避免整表进内存
    target = ensure_dir(target)
    n = 0
    with open(target, "w", encoding=encoding, newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in d.toLocalIterator():
            vals = r.asDict() if hasattr(r, "asDict") else dict(zip(header, r))
            w.writerow([vals.get(c) for c in header])
            n += 1
    return target, n


try:                                    # 给 DataFrame 挂上 toCsv，任务里可直接 df.toCsv("x.csv")
    from pyspark.sql import DataFrame as _SparkDataFrame

    _SparkDataFrame.toCsv = df_toCsv
except Exception:
    pass                                # 无 pyspark 环境（p0/2跳）静默跳过，本模块其余能力可用

toCsv = df_toCsv


# ---------------------------------------------------------------- 取数

def sql_rows(sql):
    """执行 SQL 并返回 [{列: 值}]。优先复用 vools 的 vicspark，其次 vDF。"""
    import vools                        # 显式 import（W3 改造点：不用 from vools import *）
    sp = getattr(vools, "vicspark", None)
    if sp is not None:
        return [r.asDict() for r in sp.sql(sql).collect()]
    return [r.asDict() for r in vools.vDF(sql).collect()]


def run_sql_steps(res, rows, steps, cols, error_cols=None):
    """按 steps 逐段取数并把结果追加进 rows，单段异常不中断后续段。

    steps: [(step_name, sql, mapper)]
        - mapper 为 None 时：按 cols[1:] 的列名从 Row 取值，首列写 step_name
        - mapper 为函数时：mapper(row) 返回一行 list；返回 None 表示跳过该行
    error_cols: 出错行要补齐的占位值，默认按 cols 长度补 '-'
    """
    ncol = len(cols)
    for item in steps:
        name, sql = item[0], item[1]
        mapper = item[2] if len(item) > 2 else None
        res["step"] = name
        if not sql:
            continue
        try:
            for r in sql_rows(sql):
                if mapper is not None:
                    out = mapper(r)
                    if out is not None:
                        rows.append(list(out))
                else:
                    line = [name]
                    for c in cols[1:]:
                        line.append(r.get(c))
                    rows.append(line)
        except Exception as e:
            fill = error_cols or (["-"] * (ncol - 2))
            rows.append([name] + list(fill) + [str(e).replace("\n", " ")[:180]])
    return rows


# ---------------------------------------------------------------- 收尾：CSV + 邮件

def mail_csv(path, task, ds, note="", table=DEFAULT_EMAIL, algo="lzma"):
    """打包并发邮件；返回 meta dict 或 {'error': ...}。

    依赖 Clip 侧 pack shim（compress_pack/compress_table，p3 部署目录已存在）；
    非部署环境调用会返回 {'error': ...} 而不是抛异常（真源语义保留）。
    algo 固定 lzma：生产 py3.6 下 zip/gzip/bz2 分支会传 compresslevel 而 TypeError。
    """
    try:
        import pack
        return pack.mail(path, table=table, task=task, ds=str(ds), note=note, algo=algo)
    except Exception as e:
        return {"error": str(e)[:300]}


def finish(res, rows, cols, task=None, ds=None, note="", csv_path=None,
           email_table=DEFAULT_EMAIL, send_mail=True):
    """标准收尾：写 CSV -> 发邮件 -> 回填 res。异常也会把已取到的行落盘并回传。"""

    def _tail():
        p, n = write_rows(rows, cols, csv_path or share(task + ".csv"))
        res.update({"csv": p, "rows": n})
        if send_mail:
            res["mail"] = mail_csv(p, task=task, ds=ds, note=note, table=email_table)
        res["ok"] = True
        return res

    try:
        return _tail()
    except Exception:
        res["ok"] = False
        res["err"] = traceback.format_exc()[-1200:]
        try:
            return _tail()
        except Exception as e2:
            res["write_err"] = str(e2)[:300]
            return res


# ---------------------------------------------------------------- 日期

def _as_ds(x):
    """任意日期形态 -> 'yyyyMMdd' 字符串。"""
    if x is None:
        return None
    if hasattr(x, "strftime"):
        return x.strftime("%Y%m%d")
    s = re.sub(r"\D", "", str(x))
    return s[:8] if len(s) >= 8 else s


def run_ds():
    """生产 run_date（vools.vicrun_ds）；取不到就用昨天。"""
    try:
        import vools                    # 显式 import
        d = _as_ds(getattr(vools, "vicrun_ds", None))
        if d:
            return d
    except Exception:
        pass
    return (datetime.datetime.now() - datetime.timedelta(days=1)).strftime("%Y%m%d")


def ds(diff=0, base=None, fmt="%Y%m%d"):
    """run_date 偏移若干天。vkit.ds(-1) / vkit.ds(3, base='20261001')。"""
    b = base if base is not None else run_ds()
    b = _as_ds(b)
    d = datetime.datetime.strptime(b, "%Y%m%d") + datetime.timedelta(days=int(diff))
    return d.strftime(fmt)


def ds_add(base, n):
    """在任意 ds 上加减 n 天，返回 'yyyyMMdd'。"""
    return ds(n, base=base)


def ds_range(start, end):
    """闭区间日期列表，start/end 任意形态，返回 ['yyyyMMdd']。

    区间计算改调 core 的 vools.datetime.get_date_range（已有实现，不重复造），
    函数内惰性导入；vools.datetime 不可用时回退纯 stdlib 实现。
    守卫：get_date_range 对 start>end 会自动升序返回非空，这里保持原闭区间
    语义（start>end 返回空列表）。
    """
    a, b = _as_ds(start), _as_ds(end)
    if a > b:
        return []
    try:
        from vools.datetime import get_date_range
        return get_date_range(start=a, end=b, freq="D",
                              fmt="%Y%m%d", parse_fmt="%Y%m%d")
    except Exception:
        pass
    da = datetime.datetime.strptime(a, "%Y%m%d")
    db = datetime.datetime.strptime(b, "%Y%m%d")
    out = []
    while da <= db:
        out.append(da.strftime("%Y%m%d"))
        da += datetime.timedelta(days=1)
    return out


def ds_last(n, end=None):
    """以 end（默认 run_date）为终点，取最近 n 天（升序）。"""
    e = _as_ds(end if end is not None else run_ds())
    return ds_range(ds_add(e, -(int(n) - 1)), e)


# ---------------------------------------------------------------- 表更新时间（vTb）

def full_table(tb, db=None):
    """补全库名前缀；默认库走 pyk.configs.default_db()（不写死生产库名）。"""
    if db is None:
        from vools.pyk.configs import default_db
        db = default_db()
    s = str(tb)
    return s if "." in s else db + "." + s


def location(tb):
    """表根目录（vTb.location，一次 DESCRIBE FORMATTED，内部缓存）。"""
    import vools                        # 显式 import
    return vools.vTb(tb).location


def _meta_mtime(path):
    """HDFS 路径 mtime（UTC 字符串）；失败返回 None。"""
    try:
        import vools                    # 显式 import
        ms, _ = vools.get_hdfs_file_metadata(path)
        return ms
    except Exception:
        return None


def _lag_hours(mtime):
    if not mtime:
        return None
    try:
        t = datetime.datetime.strptime(mtime, "%Y-%m-%d %H:%M:%S")
        return round((datetime.datetime.utcnow() - t).total_seconds() / 3600.0, 2)
    except Exception:
        return None


def latest_partitions(tb, n=1, date_col="ds"):
    """取最新 n 个分区的 (分区值列表, 分区串) —— 只走一次 SHOW PARTITIONS。"""
    import vools                        # 显式 import
    ft = full_table(tb)
    df = vools.get_all_partitions(ft, order_desc=True)
    pcols = [c for c in df.columns if c not in ("full_table", "partition", "ps")]
    rs = []
    for r in df.limit(int(n)).collect():
        d = r.asDict()
        rs.append(([d.get(c) for c in pcols], d.get("ps")))
    return pcols, rs


def partition_update_time(tb, values=None, n=1, date_col="ds"):
    """分区目录的最后更新时间（UTC）。

    values=None 时取最新 n 个分区；values 给单个值或列表时只查这些分区。
    返回 [{table, part, modify_time, lag_hours, path}]，按时间倒序。
    """
    import vools                        # 显式 import
    ft = full_table(tb)
    root = location(tb)
    pcols, parts = latest_partitions(ft, n=n, date_col=date_col)
    if values is not None:
        if not isinstance(values, (list, tuple)):
            values = [values]
        parts = [([str(v)], None) for v in values]
    out = []
    for vals, _ps in parts:
        sub = "/".join(["%s=%s" % (c, v) for c, v in zip(pcols, vals)])
        p = root + "/" + sub if root else None
        ms = _meta_mtime(p) if p else None
        out.append({"table": ft, "part": sub, "modify_time": ms,
                    "lag_hours": _lag_hours(ms), "path": p})
    out.sort(key=lambda x: x.get("modify_time") or "", reverse=True)
    return out


def part_times(tb, where=None):
    """全部（或 where 过滤后的）分区更新时间，走 vTb.get_modify_time_of_parts。

    返回 [{modify_time, <分区列>...}]，按 modify_time 倒序。
    """
    import vools                        # 显式 import
    df = vools.vTb(tb).get_modify_time_of_parts(where)
    if df is None:
        return []
    cols = list(df.columns)
    rs = [r.asDict() for r in df.collect()]
    rs.sort(key=lambda x: str(x.get("modify_time") or ""), reverse=True)
    return rs


def ods_update_rows(tables, n=1, block="ods_update", date_col="ds"):
    """批量出「ODS 表最新分区 + 更新时间」证据行，列序与 COLS 六列一致：

        [block, table, ds, metric, value, detail]

    metric=part_modify_time，value=mtime（UTC），detail='lag_h=..;part=ds=..'
    只追溯到 ODS 层，不再往上游业务表追。
    """
    rows = []
    for tb in tables:
        try:
            for it in partition_update_time(tb, n=n, date_col=date_col):
                part = it.get("part") or ""
                val = part.split("=")[-1] if "=" in part else part
                rows.append([block, it["table"].split(".")[-1], val,
                             "part_modify_time", it.get("modify_time"),
                             "lag_h=%s;part=%s" % (it.get("lag_hours"), part)])
        except Exception as e:
            rows.append([block, str(tb), "-", "meta_err", "-",
                         str(e).replace("\n", " ")[:180]])
    return rows
