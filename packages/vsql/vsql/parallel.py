# -*- coding: utf-8 -*-
"""vools.sql.vsql.parallel — vsql @loop 并行模式（PG 任务表 + 多 engine 抢任务）。

搬迁自 Clip 真源 D:/work/Clip/Jump/common/vsql_parallel.py（2026-11-24
vsql 并行对齐）。一个任务 = @loop 的一次迭代（该迭代下所有段按原顺序执行）。

用法（不写 parallel_work_id 就走 parser.py 的串行 Job.run，行为不变）：
    python -m vools.sql.vsql.parallel run t.vsql --loop DSS=202601,202602 --engine-id eng1
    python -m vools.sql.vsql.parallel run t.vsql --loop DSS=202601,202602 --engine-id eng2
    python -m vools.sql.vsql.parallel tasks --run-key <key>
    python -m vools.sql.vsql.parallel reset --run-key <key> [--failed-only]

设计要点（与 Clip 真源一致）：
  - run_key = 模板绝对路径 + 全文 + 变量取值（改模板/改变量 = 新批次）
  - 同一 run_key 多 engine 并发靠 FOR UPDATE SKIP LOCKED，不会重复执行
  - 执行期每 60s 刷新 lock_time（独立连接），超过 --stale-min 无心跳即回收
  - 资源/环境类错误才重试；代码、语法、表结构类一次就 FAILED

vools 化差异（去生产耦合，语义不变）：
  - psycopg2 可选导入：缺失不让 import 崩，建 TaskQueue 时给明确提示
    （沿用 vools.db.look_upon 的范式）
  - DSN 可注入：TaskQueue(dsn=...) > LUX_PG_DSN > 可选 vools.clip.vault.pg_dsn()
    Clip 真源硬依赖 vault，本模块不硬依赖
  - 表名可 env 覆盖 LUX_VSQL_TASK_TABLE，默认 vic_vsql_tasks（协议对齐 Clip）

Python 3.6 兼容：不用 f-string / 海象 / dataclasses。
"""
import argparse
import os
import re
import socket
import sys
import threading
import time
import traceback

from .errors import VsqlError
from .parser import compile_file
from .runtime import default_runtime

__all__ = [
    # G6：供 Clip 消费方从包层 import 的常量/工具，与包 __init__ 对齐
    "TASKS", "DDL_TABLE", "DDL_INDEX", "DDL_INDEX_NAME", "RETRY_HINTS",
    "log_msg", "is_retryable", "get_dsn", "auto_engine_id",
    "TaskQueue", "run_parallel", "main", "parallel_main",
]

# psycopg2 可选导入：缺失时只在建 TaskQueue 报错，不影响 import 本模块。
try:
    import psycopg2 as _psycopg2
except ImportError:                              # pragma: no cover
    _psycopg2 = None

# 表名可配置；默认与 Clip 真源一致，保证任务表协议兼容。
TASKS = os.environ.get("LUX_VSQL_TASK_TABLE", "vic_vsql_tasks")
_SAFE_TABLE = re.compile(r"^[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)?$")

DDL_TABLE = (
    "create table if not exists " + TASKS + " (\n"
    "  id            bigserial primary key,\n"
    "  run_key       varchar(64)  not null,\n"
    "  tpl_path      text         not null,\n"
    "  item_no       int          not null,\n"
    "  item_name     varchar(200) not null,\n"
    "  loop_vals     jsonb        not null default '{}',\n"
    "  state         varchar(20)  not null default 'PENDING',\n"
    "  engine_id     varchar(64),\n"
    "  retry_count   int          default 0,\n"
    "  max_retries   int          default 1,\n"
    "  start_time    timestamptz,\n"
    "  end_time      timestamptz,\n"
    "  lock_time     timestamptz,\n"
    "  rows_affected bigint,\n"
    "  last_error    text,\n"
    "  created_at    timestamptz  default now(),\n"
    "  unique (run_key, item_no)\n"
    ")"
)
# G7：索引名随 TASKS 派生；默认表名下必须与 Clip 逐字一致
# （TASKS="vic_vsql_tasks" → "idx_vic_vsql_tasks_claim"）。用 _safe 名避免超长/非法字符。
_index_base = re.sub(r"[^A-Za-z0-9_]", "_", TASKS)
DDL_INDEX_NAME = ("idx_%s_claim" % _index_base)[:63]
DDL_INDEX = (
    "create index if not exists " + DDL_INDEX_NAME + " on " + TASKS +
    " (run_key, state, id)"
)

# 资源/环境类错误才重试；代码、语法、表结构类一次就 FAILED（对齐 Clip）。
RETRY_HINTS = (
    "outofmemory", "out of memory", "oom",
    "resource temporarily unavailable", "insufficient resources",
    "queue is full", "capacity", "no available",
    "timed out", "timeout",
    "connection reset", "connection refused", "temporarily unavailable",
    "closedchannel", "broken pipe",
    "no space left", "too many open files",
    "deadlock detected", "lock timeout",
    "shuffle fetch failed", "fetchfailedexception",
    "lost executor", "container from a bad node",
)


def is_retryable(err):
    """资源/环境类错误返回 True；其余（代码/语法/表结构）False。"""
    low = str(err or "").lower()
    for h in RETRY_HINTS:
        if h in low:
            return True
    return False


def get_dsn():
    """连接串解析：LUX_PG_DSN > 可选 vools.clip.vault.pg_dsn()。

    Clip 真源硬依赖 vault；本模块不硬依赖——vault 缺失或未配时静默回退 env。
    G3：env 优先的既定口径不变；但当 env 与 vault 同时存在且值不同时，
    用 log_msg 向 stderr 告警一次（提示配置漂移），不改变返回值优先级。
    """
    dsn = os.environ.get("LUX_PG_DSN", "")
    vault_dsn = ""
    try:
        from vools.clip import vault
        vault_dsn = vault.pg_dsn() or ""
    except Exception:
        pass
    if dsn and vault_dsn and dsn != vault_dsn:
        log_msg("警告: LUX_PG_DSN 与 vault.pg_dsn() 同时存在且值不同；"
                "按既定优先级采用 LUX_PG_DSN(env)，请核对配置漂移")
    return dsn or vault_dsn


def auto_engine_id():
    return "%s-%s" % (socket.gethostname(), os.getpid())


def log_msg(msg):
    sys.stderr.write("[vsql-par] " + msg + "\n")
    sys.stderr.flush()


class TaskQueue(object):
    """任务表薄封装：建表 / 插入 / 抢 / 完成 / 回收 / 汇总。

    dsn 可注入（对齐 vools 去耦合纪律）：显式 dsn > get_dsn()。
    """

    HEARTBEAT = 60

    def __init__(self, dsn=None, tasks=TASKS):
        if _psycopg2 is None:
            raise RuntimeError(
                "vools.sql.vsql.parallel 需要 psycopg2：请 pip install psycopg2-binary")
        if not _SAFE_TABLE.match(tasks or ""):
            raise ValueError("非法任务表名：%r" % (tasks,))
        self.psycopg2 = _psycopg2
        self.dsn = dsn or get_dsn()
        if not self.dsn:
            raise RuntimeError(
                "没有可用的 PG 连接串（LUX_PG_DSN / vools.clip.vault 均为空）；"
                "也可直接 TaskQueue(dsn=...) 注入")
        self.tasks = tasks
        self.conn = _psycopg2.connect(self.dsn)
        self.conn.autocommit = False
        self._hb_stop = None

    # ---------- 建表 / 插入 ----------

    def ensure_table(self):
        # psycopg2 一次 execute 只能一条语句，DDL 必须逐条执行。
        cur = self.conn.cursor()
        try:
            cur.execute(DDL_TABLE)
            cur.execute(DDL_INDEX)
            self.conn.commit()
        finally:
            cur.close()

    def insert_items(self, run_key, tpl_path, groups, keep_days=30):
        """幂等插入任务；顺手清理 N 天前已终态的行。"""
        import json
        cur = self.conn.cursor()
        added = 0
        try:
            for i, (vals, _segs) in enumerate(groups, 1):
                if vals:
                    name = ",".join(["%s=%s" % (k, vals[k]) for k in sorted(vals)])
                else:
                    name = "seg%d" % i
                cur.execute(
                    "insert into " + self.tasks + " (run_key, tpl_path, item_no, item_name, loop_vals) "
                    "values (%s,%s,%s,%s,%s::jsonb) "
                    "on conflict (run_key, item_no) do nothing",
                    (run_key, tpl_path, i, name[:200], json.dumps(vals, ensure_ascii=False)))
                added += cur.rowcount
            cur.execute(
                "delete from " + self.tasks + " where created_at < now() - interval '1 day' * %s "
                "and state in ('COMPLETED','FAILED')", (keep_days,))
            self.conn.commit()
        finally:
            cur.close()
        return added

    # ---------- 抢 / 完成 ----------

    def claim(self, run_key, engine_id):
        cur = self.conn.cursor()
        try:
            cur.execute(
                "with c as (select id from " + self.tasks + " "
                " where run_key=%s and state='PENDING' order by id limit 1 "
                " for update skip locked) "
                "update " + self.tasks + " t set state='RUNNING', engine_id=%s, "
                "start_time=now(), lock_time=now() "
                "from c where t.id=c.id "
                "returning t.id, t.item_no, t.item_name, t.loop_vals::text, "
                "coalesce(t.retry_count,0), coalesce(t.max_retries,1)",
                (run_key, engine_id))
            row = cur.fetchone()
            self.conn.commit()
            return row
        finally:
            cur.close()

    def done(self, task_id, ok, err=None, rows=None):
        cur = self.conn.cursor()
        try:
            if ok:
                cur.execute("update " + self.tasks + " set state='COMPLETED', end_time=now(), "
                            "last_error=null, rows_affected=%s where id=%s", (rows, task_id))
            else:
                cur.execute("select coalesce(retry_count,0), coalesce(max_retries,1) from "
                            + self.tasks + " where id=%s", (task_id,))
                r = cur.fetchone() or (0, 1)
                if is_retryable(err) and r[0] < r[1]:
                    cur.execute("update " + self.tasks + " set state='PENDING', "
                                "retry_count=coalesce(retry_count,0)+1, lock_time=null, "
                                "engine_id=null, last_error=%s where id=%s",
                                (str(err)[:6000], task_id))
                else:
                    cur.execute("update " + self.tasks + " set state='FAILED', end_time=now(), "
                                "last_error=%s where id=%s", (str(err)[:6000], task_id))
            self.conn.commit()
        finally:
            cur.close()

    def reclaim_stale(self, run_key, stale_min):
        """RUNNING 超过 N 分钟无心跳 → 崩溃兜底回收。

        回收时同样计入 retry_count：未耗尽 → 回 PENDING 重试；已耗尽 → 直接
        FAILED。否则稳定打死 worker 的任务（永远走不到 done）会被无限回收，
        pending_count 始终 > 0，批次无法收敛。
        """
        cur = self.conn.cursor()
        try:
            stale_where = (
                " where run_key=%s and state='RUNNING' "
                "and coalesce(lock_time, start_time) < now() - interval '1 minute' * %s")
            # 重试已耗尽：置 FAILED，批次得以收敛
            cur.execute(
                "update " + self.tasks + " set state='FAILED', end_time=now(), "
                "engine_id=null, lock_time=null, "
                "last_error='worker 无心跳且重试已耗尽'" + stale_where +
                " and coalesce(retry_count,0) >= coalesce(max_retries,1)",
                (run_key, stale_min))
            exhausted = cur.rowcount
            # 尚可重试：回 PENDING 并计数 +1（与 done 的重试口径一致）
            cur.execute(
                "update " + self.tasks + " set state='PENDING', engine_id=null, "
                "lock_time=null, retry_count=coalesce(retry_count,0)+1" + stale_where +
                " and coalesce(retry_count,0) < coalesce(max_retries,1)",
                (run_key, stale_min))
            n = cur.rowcount + exhausted
            self.conn.commit()
            return n
        finally:
            cur.close()

    def pending_count(self, run_key):
        cur = self.conn.cursor()
        try:
            cur.execute("select count(*) from " + self.tasks + " where run_key=%s "
                        "and state in ('PENDING','RUNNING')", (run_key,))
            n = cur.fetchone()[0]
            self.conn.commit()
            return n
        finally:
            cur.close()

    def summary(self, run_key):
        cur = self.conn.cursor()
        try:
            cur.execute("select state, count(*) from " + self.tasks
                        + " where run_key=%s group by 1 order by 1", (run_key,))
            d = dict(cur.fetchall())
            self.conn.commit()
            return d
        finally:
            cur.close()

    def failures(self, run_key, limit=10):
        cur = self.conn.cursor()
        try:
            cur.execute("select item_name, left(coalesce(last_error,''), 300) from "
                        + self.tasks + " where run_key=%s and state='FAILED' "
                        "order by item_no limit %s", (run_key, limit))
            rows = cur.fetchall()
            self.conn.commit()
            return rows
        finally:
            cur.close()

    def export_csv(self, run_key, path):
        """导出批次监控 CSV：summary（state,count）+ failures 全量明细。

        替代现场「PG 直查」；path 覆盖写、utf-8-sig（带 BOM，Excel 可直接打开）。
        返回导出的失败行数。
        """
        import csv
        cur = self.conn.cursor()
        try:
            cur.execute("select state, count(*) from " + self.tasks
                        + " where run_key=%s group by 1 order by 1", (run_key,))
            summary_rows = cur.fetchall()
            cur.execute("select item_no, item_name, left(coalesce(last_error,''), 500) from "
                        + self.tasks + " where run_key=%s and state='FAILED' "
                        "order by item_no", (run_key,))
            fail_rows = cur.fetchall()
            self.conn.commit()
        finally:
            cur.close()
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["section", "state", "item_no", "item_name", "detail"])
            for state, cnt in summary_rows:
                w.writerow(["summary", state, "", "", str(cnt)])
            for item_no, name, err in fail_rows:
                w.writerow(["failure", "FAILED", item_no, name, err])
        return len(fail_rows)

    def reset(self, run_key, failed_only=False):
        cur = self.conn.cursor()
        try:
            if failed_only:
                cur.execute("update " + self.tasks + " set state='PENDING', retry_count=0, "
                            "last_error=null, engine_id=null, start_time=null, end_time=null, "
                            "lock_time=null where run_key=%s and state='FAILED'", (run_key,))
            else:
                cur.execute("update " + self.tasks + " set state='PENDING', retry_count=0, "
                            "last_error=null, engine_id=null, start_time=null, end_time=null, "
                            "lock_time=null where run_key=%s "
                            "and state in ('FAILED','COMPLETED','RUNNING')", (run_key,))
            n = cur.rowcount
            self.conn.commit()
            return n
        finally:
            cur.close()

    # ---------- 心跳 ----------

    def start_heartbeat(self, task_id):
        """独立连接每 60s 刷 lock_time（不用主连接，避免长事务占用）。"""
        if self.HEARTBEAT <= 0:
            return
        stop = threading.Event()
        dsn = self.dsn
        tasks = self.tasks
        psycopg2 = self.psycopg2
        interval = self.HEARTBEAT

        def beat():
            while not stop.wait(interval):
                conn = None
                try:
                    conn = psycopg2.connect(dsn)
                    cur = conn.cursor()
                    cur.execute("update " + tasks + " set lock_time=now() "
                                "where id=%s and state='RUNNING'", (task_id,))
                    conn.commit()
                    cur.close()
                except Exception:
                    pass
                finally:
                    if conn is not None:
                        try:
                            conn.close()
                        except Exception:
                            pass

        t = threading.Thread(target=beat)
        t.daemon = True
        t.start()
        self._hb_stop = stop

    def stop_heartbeat(self):
        if self._hb_stop is not None:
            self._hb_stop.set()
            self._hb_stop = None

    def close(self):
        self.stop_heartbeat()
        try:
            self.conn.close()
        except Exception:
            pass


def run_parallel(job, rt, run_key, engine_id, ctx=None, check=False, dry_run=False,
                 poll=15, stale_min=30, log=log_msg):
    """并行执行：插入任务 → 循环抢 → 执行 → 全部终态退出。

    ctx 必须由调用方传入（含 --loop 覆盖后的变量）；不传才自己 eval_vars，
    否则外部注入的循环变量会被丢弃，导致 groups 为空（对齐 Clip 注释）。
    """
    if ctx is None:
        ctx = job.eval_vars(rt)
    groups = job.groups(ctx)
    if not groups:
        log("模板没有可执行段，退出")
        return {"run_key": run_key, "items": 0}

    q = TaskQueue()
    try:
        q.ensure_table()
        added = q.insert_items(run_key, job.path, groups)
        log("run_key=%s engine=%s 任务 %d 个（新增 %d，复用 %d）"
            % (run_key[:12], engine_id, len(groups), added, len(groups) - added))

        idx = 0
        while True:
            claimed = q.reclaim_stale(run_key, stale_min)
            if claimed:
                log("回收 %d 个无心跳 RUNNING 任务" % claimed)

            row = q.claim(run_key, engine_id)
            if row:
                task_id, item_no, item_name, loop_vals, _rc, _mr = row
                log("领取 [%d/%d] %s" % (item_no, len(groups), item_name))
                q.start_heartbeat(task_id)
                try:
                    import json
                    vals = json.loads(loop_vals or "{}")
                    segs = groups[item_no - 1][1]
                    n = 0
                    for k, seg in enumerate(segs, 1):
                        kind, cnt = job._exec_one(rt, ctx, seg, vals, check, dry_run,
                                                  {}, log, idx + k)
                        if kind == "ok":
                            n += cnt
                    idx += len(segs)
                    q.done(task_id, True, rows=n)
                    log("完成 %s（%d 条语句）" % (item_name, n))
                except Exception as e:
                    err = traceback.format_exc()[-6000:]
                    q.done(task_id, False, err)
                    log("失败 %s：%s" % (item_name, str(e)[:200]))
                finally:
                    q.stop_heartbeat()
                continue

            if q.pending_count(run_key) == 0:
                break
            time.sleep(poll)

        s = q.summary(run_key)
        log("批次收尾：%s" % ", ".join(["%s=%s" % (k, v) for k, v in sorted(s.items())]))
        fails = q.failures(run_key)   # 默认只取前 10 条明细，仅用于日志展示
        for name, err in fails:
            log("失败明细 %s：%s" % (name, err.replace("\n", " ")[:200]))
        # 失败总数取自 summary 全量计数，不能用 len(fails)（会被 limit=10 截断）
        return {"run_key": run_key, "items": len(groups), "states": s,
                "failed": s.get("FAILED", 0)}
    finally:
        q.close()


# ---------------------------------------------------------------- CLI

def _parse_loop_overrides(items):
    out = {}
    for s in items or []:
        if "=" not in s:
            raise SystemExit("--loop 格式应为 VAR=值1,值2，收到 %s" % s)
        k, v = s.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="vools.sql.vsql.parallel", description="vsql @loop 并行模式（PG 任务表）")
    p.add_argument("cmd", choices=["run", "tasks", "reset"])
    p.add_argument("file", nargs="?", default="")
    p.add_argument("--engine-id", default="")
    p.add_argument("--date", default="", help="run_date，默认今天")
    p.add_argument("--loop", action="append", default=[], help="VAR=值1,值2")
    p.add_argument("--check", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--run-key", default="")
    p.add_argument("--failed-only", action="store_true")
    p.add_argument("--stale-min", type=int, default=30)
    p.add_argument("--poll", type=int, default=15)
    args = p.parse_args(argv)

    if args.cmd == "tasks":
        q = TaskQueue()
        try:
            s = q.summary(args.run_key)
            print("run_key=%s" % args.run_key)
            for k in sorted(s):
                print("  %-10s %d" % (k, s[k]))
            for name, err in q.failures(args.run_key):
                print("  FAILED %-30s %s" % (name, err.replace("\n", " ")[:160]))
        finally:
            q.close()
        return 0

    if args.cmd == "reset":
        q = TaskQueue()
        try:
            n = q.reset(args.run_key, failed_only=args.failed_only)
            print("已重置 %d 行 -> PENDING" % n)
        finally:
            q.close()
        return 0

    if not args.file:
        raise SystemExit("run 需要模板路径")

    try:
        job = compile_file(args.file)
        loop = job.parallel_loop()
        if loop is None:
            raise SystemExit("模板没有声明 parallel_work_id，请直接用 vsql 串行执行（Job.run）")

        engine_id = (args.engine_id or os.environ.get("VSQ_ENGINE_ID", "")
                     or (loop.parallel_work_id or "") or auto_engine_id())

        run_date = args.date
        if not run_date:
            import datetime
            run_date = datetime.date.today().strftime("%Y%m%d")
        rt = default_runtime(run_date=run_date, log=log_msg)

        ctx = job.eval_vars(rt)
        for k, v in _parse_loop_overrides(args.loop).items():
            ctx.put(k, v)

        key = job.run_key(ctx)
        r = run_parallel(job, rt, key, engine_id, ctx=ctx, check=args.check,
                         dry_run=args.dry_run, poll=args.poll,
                         stale_min=args.stale_min)
        print("done: %s" % r)
        return 0 if not r.get("failed") else 1
    except VsqlError as e:
        sys.stderr.write("ERROR: %s\n" % e)
        return 2


# G6：包层别名，供 Clip 消费方 from vools.sql.vsql import parallel_main
parallel_main = main


if __name__ == "__main__":
    sys.exit(main())
