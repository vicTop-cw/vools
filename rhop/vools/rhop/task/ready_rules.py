# -*- coding: utf-8 -*-
"""vools.rhop.task.ready_rules - 工作流批次编排的纯规则层

真源：``D:/work/Clip/Jump/common/tasks_ready.py`` 与 ``tasks_reaper.py``（只读搬迁）。

Clip 侧的 ``tasks_ready`` 是"通用工作流头节点"：tpl（任务定义）/ runs（一天一批）
/ tasks（执行层任务表）三表编排。本模块只搬迁其**纯规则面**与 DB-API 推进函数，
复用 ``vools.rhop.task`` 既有的 TaskQueue/TaskStore（不重写队列与存储）：

* 常量 ``ACTIVE`` / ``RETRYABLE_HINTS``
* 规则函数 ``is_retryable`` / ``last_line`` / ``split_list`` / ``skip_reason``
* 日期函数 ``today_str`` / ``shift_date`` / ``yesterday_str`` / ``weekday_of``
  / ``is_month_end``
* DSN ``default_dsn``（LUX_PG_DSN > vault 可选导入 > configs 可选导入，
  任一环节缺失静默回退）
* 状态推进 ``tick``（纯 DB-API：上游失败阻塞 / 解锁 / 重试 / 僵尸回收）
* 告警组装 ``alert_blocked``（发送段尽力而为，见 INTENTIONAL_DIFFS）
* 头节点 ``Ready``（PG 编排面；``main`` 不搬——入口属运行面）

``tasks_reaper`` 的 ``main`` / ``parse_args`` / 常驻轮询不搬；其回收逻辑
（``tick`` + ``ACTIVE`` + ``default_dsn``）直接复用本模块同名符号。

py3.6 兼容：禁 f-string / walrus / dataclasses。psycopg2 全程惰性导入，
import 本模块不连接任何数据库。
"""
from __future__ import absolute_import

import calendar
import json
import os
import tempfile
import time
import traceback

#: 仍算「活跃」的任务状态（tick/finish_status 用）
ACTIVE = ("PENDING", "LOCKED", "RUNNING", "RETRY_PENDING")

# 只有资源/环境类错误才自动重试；代码、语法、表结构错误重试没用，直接 BLOCKED
RETRYABLE_HINTS = (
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

#: 本模块相对 Clip 真源的登记差异（计划 §4.2 INTENTIONAL_DIFFS 口径）
INTENTIONAL_DIFFS = (
    "default_dsn 优先级为 LUX_PG_DSN > vault > configs（steward 指定）；"
    "Clip 真源为 vault > LUX_PG_DSN > configs",
    "alert_blocked 发送段：真源用 Clip pack.mail_bytes / compress_pack 写 vic_email2；"
    "vools 侧先尝试 vools.pyk.pack.mail_bytes（存在才调用），失败回退写本地临时 JSON，"
    "不再复刻 compress_pack 写表",
    "Ready.main 不搬（入口属运行面）；tasks_reaper 的 main/parse_args/常驻轮询不搬",
)


def is_retryable(err):
    """错误是否属于「资源/环境临时问题」，值得自动重试。"""
    s = (err or "").lower()
    return any(h in s for h in RETRYABLE_HINTS)


def last_line(err, n=180):
    """取错误文本最后一个非空行（截到 n 字符），空输入回 'unknown'。"""
    lines = [x for x in (err or "").splitlines() if x.strip()]
    return lines[-1][:n] if lines else "unknown"


def default_dsn():
    """LUX_PG_DSN 优先，其次 vault（可选导入），最后 configs（可选导入）。

    任一环节缺失/失败静默回退（真源口径）；全空返回 ""。
    """
    d = os.environ.get("LUX_PG_DSN", "")
    if d:
        return d
    try:
        import vault
        d = vault.pg_dsn()
        if d:
            return d
    except Exception:
        pass
    try:
        import configs
        c = configs.postgre_connect
        return "host=%s port=%s dbname=%s user=%s password=%s" % (
            c["host"], c["port"], c["dbname"], c["user"], configs.get_pg_password())
    except Exception:
        return ""


def split_list(s):
    """逗号分隔字符串 -> 小写、去反引号、去空白的表名列表；空输入返回 []。"""
    if not s:
        return []
    return [x.strip().lower().replace("`", "") for x in str(s).split(",") if x.strip()]


def today_str():
    """调度日（UTC+8），zoneinfo 不可用时退 time.strftime。"""
    try:
        from datetime import datetime, timedelta, timezone
        return (datetime.now(timezone(timedelta(hours=8)))).strftime("%Y%m%d")
    except Exception:
        return time.strftime("%Y%m%d")


def shift_date(ds, days):
    """%Y%m%d 日期字符串平移 days 天（非法格式抛 ValueError，与真源一致）。"""
    from datetime import datetime, timedelta
    return (datetime.strptime(ds, "%Y%m%d") + timedelta(days=days)).strftime("%Y%m%d")


def yesterday_str():
    """数据日期默认值：调度日的前一天（T-1）。"""
    return shift_date(today_str(), -1)


def weekday_of(ds):
    """0=周一 … 6=周日。"""
    from datetime import datetime
    return datetime.strptime(str(ds), "%Y%m%d").weekday()


def is_month_end(ds):
    """ds 是否为其所在月的最后一天（28/29/30/31 都算）。"""
    d = _parse_ds(ds)
    return d.day == calendar.monthrange(d.year, d.month)[1]


def _parse_ds(ds):
    from datetime import datetime
    return datetime.strptime(str(ds), "%Y%m%d")


def skip_reason(policy, run_date):
    """run_policy 判定：返回跳过原因（字符串）表示本批次直接置 COMPLETED；None 表示正常跑。

      0  = 结果落 ds 日切分区表，run_date 决定写哪个分区 -> 回溯有效，任何数据日都跑
      1  = 结果不落 ds 日切分区（全量表/其他分区）-> 回溯没意义，只有数据日=昨天才跑
      4  = 废弃，永不跑
      7  = 仅数据日是周日才跑
      31 = 仅数据日是月底才跑
    """
    p = int(policy or 0)
    if p == 4:
        return "废弃任务"
    if p == 1 and str(run_date) != yesterday_str():
        return "全量表回溯无意义，只跑最新一天"
    if p == 7 and weekday_of(run_date) != 6:
        return "非周日"
    if p == 31 and not is_month_end(run_date):
        return "非月底"
    return None


def tick(conn, tasks, run_id):
    """状态推进（head 与 worker 共用）：上游失败阻塞 / 解锁 / 重试 / 超时回收。

    纯 DB-API（conn.cursor/execute），便于 fake conn 单测；真 PG 行为与真源一致。
    """
    cur = conn.cursor()
    try:
        cur.execute(
            "update " + tasks + " t set state='BLOCKED', block_type='upstream', "
            "block_reason='依赖任务失败: ' || coalesce((select string_agg(p.task_key,',') from "
            + tasks + " p where p.task_id = any(coalesce(t.deps,'{}')) "
            "and p.state in ('FAILED','BLOCKED')),'') "
            "where t.run_id=%s and t.state in ('PENDING','RETRY_PENDING') and exists ("
            " select 1 from " + tasks + " p where p.task_id = any(coalesce(t.deps,'{}')) "
            " and p.state in ('FAILED','BLOCKED'))", (run_id,))
        cur.execute(
            "update " + tasks + " t set state='PENDING', block_type=null, block_reason=null "
            "where t.run_id=%s and t.state='BLOCKED' and t.block_type='upstream' and not exists ("
            " select 1 from " + tasks + " p where p.task_id = any(coalesce(t.deps,'{}')) "
            " and p.state<>'COMPLETED')", (run_id,))
        cur.execute(
            "update " + tasks + " set state='PENDING', retry_count=coalesce(retry_count,0)+1, "
            "block_type=null, block_reason=null "
            "where run_id=%s and state='FAILED' and coalesce(retry_count,0) < coalesce(max_retries,3)",
            (run_id,))
        cur.execute(
            "update " + tasks + " set state='BLOCKED', block_type='error', "
            "block_reason='重试 ' || coalesce(retry_count,0) || ' 次仍失败' "
            "where run_id=%s and state='FAILED' and coalesce(retry_count,0) >= coalesce(max_retries,3)",
            (run_id,))
        # RUNNING 僵尸回收：以 lock_time 心跳为准（worker 执行期每 60s 刷新），
        # 没有心跳才回退 start_time。阈值可配，默认 30 分钟。
        # 2026-11-24 故障根修：原实现固定 6 小时且只在 worker 的 tick 里跑，
        # worker 全退出后无人回收，任务永久停在 RUNNING。
        try:
            stale_min = int(os.environ.get("TASKS_STALE_MINUTES", "30"))
        except Exception:
            stale_min = 30
        cur.execute(
            "update " + tasks + " set state='PENDING', worker_id=null, lock_time=null, "
            "block_type='timeout', block_reason=%s "
            "where run_id=%s and state='RUNNING' "
            "and coalesce(lock_time, start_time) < now() - interval '1 minute' * %s",
            ("RUNNING 超过 %d 分钟无心跳，自动回收" % stale_min, run_id, stale_min))
        cur.execute(
            "update " + tasks + " set state='PENDING', worker_id=null, lock_time=null "
            "where run_id=%s and state='LOCKED' and lock_time < now() - interval '10 minutes'",
            (run_id,))
    finally:
        cur.close()


def alert_blocked(conn, tasks, run_id, workflow, status):
    """阻塞收尾告警：组装 blocked/failed 明细 JSON 并投递。

    发送段（INTENTIONAL_DIFFS）：优先 ``vools.pyk.pack.mail_bytes``（存在才调用，
    写 vic_email2 由 Superset 计划发信）；不可用时回退写本地临时 JSON 文件保留证据。
    任何异常吞掉并打 traceback（告警不应打断编排主流程，与真源一致）。
    """
    try:
        cur = conn.cursor()
        cur.execute(
            "select run_id, task_key, node_no, retry_count, max_retries, block_type, "
            "block_reason, left(coalesce(last_error,''), 4000), start_time, end_time, worker_id "
            "from " + tasks + " where run_id=%s and state in ('BLOCKED','FAILED') "
            "order by task_key limit 200", (run_id,))
        rows = cur.fetchall()
        cur.close()
        body = {"workflow": workflow, "run_id": run_id, "status": status,
                "blocked": [list(r) for r in rows]}
        text = json.dumps(body, ensure_ascii=False, default=str)
        print("[alert] wf=%s run=%s status=%s blocked=%d"
              % (workflow, run_id, status, len(rows)))
        name = "%s_%s.json" % (workflow, run_id)
        try:
            from vools.pyk import pack
            if hasattr(pack, "mail_bytes"):
                pack.mail_bytes(text.encode("utf-8"), name, table="vic_email2",
                                task="%s_%s" % (workflow, run_id), ds=run_id.split("_")[0],
                                note="%s %s" % (workflow, status))
                return
        except Exception:
            pass
        p = os.path.join(tempfile.gettempdir(), name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        print("[alert] 已落盘 %s（vools 侧无 vic_email2 发送通道，留证据待人工发信）" % p)
    except Exception:
        traceback.print_exc()


class Ready(object):
    """工作流头节点（tpl/runs/tasks 三表编排，PG 面）。

    与真源 1:1：实例化时才惰性导入 psycopg2（import 本模块不崩）；
    ``main`` 不搬（入口属运行面，由工作流侧薄壳传参调用各方法）。
    """

    def __init__(self, tpl, runs, tasks, workflow="wf", dsn=None,
                 idle_exit=900, poll=30, precheck_template="", precheck_offset_days=0,
                 precheck_priority=999):
        import psycopg2
        self.psycopg2 = psycopg2
        self.dsn = dsn or default_dsn()
        self.tpl = tpl
        self.runs = runs
        self.tasks = tasks
        self.workflow = workflow
        self.idle_exit = idle_exit
        self.poll = poll
        self.precheck_template = precheck_template
        self.precheck_offset_days = precheck_offset_days
        self.precheck_priority = precheck_priority
        self.conn = self.psycopg2.connect(self.dsn)
        self.conn.autocommit = True

    def q(self, sql, args=None, fetch=False):
        cur = self.conn.cursor()
        cur.execute(sql, args or ())
        rows = cur.fetchall() if fetch else None
        cur.close()
        return rows

    # ---------- dry-run：只读模板表，校验依赖图 ----------
    def dry_run(self):
        rows = self.q(
            "select task_key, node_no, template_paths, output_tables, input_tables, "
            "deps_by, depends_on, enabled, coalesce(run_policy,0) "
            "from " + self.tpl + " order by task_key", fetch=True)
        errs, warns = [], []
        outs, edges, keys = {}, {}, set()
        for r in rows:
            key = r[0]
            keys.add(key)
            for t in split_list(r[3]):
                outs.setdefault(t, []).append(key)
            edges[key] = set()
        for r in rows:
            key, node, paths, out, inp, deps_by, manual, enabled, policy = r
            if not enabled:
                continue
            if int(policy or 0) not in (0, 1, 4, 7, 31):
                errs.append("%s: run_policy=%s 不是合法枚举（0/1/4/7/31）" % (key, policy))
            if deps_by == 1:
                for t in split_list(inp):
                    for p in outs.get(t, []):
                        if p != key:
                            edges[key].add(p)
            elif deps_by == 2:
                warns.append("%s: deps_by=2，依赖交给 cron_py_fun" % key)
            else:
                warns.append("%s: deps_by=0，不等待任何依赖" % key)
            for p in (manual or []):
                if p not in keys:
                    errs.append("%s: depends_on 指向不存在的 %s" % (key, p))
                else:
                    edges[key].add(p)
            for p in str(paths or "").split(","):
                p = p.strip()
                if p and not os.path.exists(p):
                    warns.append("%s: 模板当前不可读（部署后才有）：%s" % (key, p))
        for t, ks in outs.items():
            if len(ks) > 1:
                errs.append("输出表冲突 %s：%s" % (t, ",".join(ks)))
        order, seen = [], {}

        def dfs(k):
            if seen.get(k) == 2:
                return
            if seen.get(k) == 1:
                errs.append("依赖成环：%s" % k)
                return
            seen[k] = 1
            for p in sorted(edges.get(k, ())):
                dfs(p)
            seen[k] = 2
            order.append(k)

        for k in sorted(edges):
            dfs(k)
        print("[dry-run] wf=%s tasks=%d edges=%d"
              % (self.workflow, len(rows), sum(len(v) for v in edges.values())))
        print("[dry-run] 顺序: " + " -> ".join(order))
        for w in warns:
            print("  warn : " + w)
        for e in errs:
            print("  ERROR: " + e)
        return 0 if not errs else 1

    # ---------- 建 run / 复制 / 推依赖 ----------
    def ensure_run(self, run_date, run_id=None, force=False):
        """run_date = 数据日期（T-1）；run_id = 调度日批次（如 20261123_01）。

        两者解耦：同一批数据当天只能调度一次，用调度日做 run_id 才不会和
        「昨天数据昨天已跑过」的批次撞名。
        """
        if run_id:
            rows = self.q("select run_id, status from " + self.runs + " where run_id=%s",
                          (run_id,), True)
            if rows:
                return run_id
            raise SystemExit("run 不存在: " + run_id)
        sched = today_str()
        rows = self.q("select run_id, status, run_date from " + self.runs
                      + " where left(run_id, 8)=%s order by run_id", (sched,), True)
        if rows and not force:
            # 幂等：只有「数据日相同」才复用；数据日不同说明是回溯补跑，必须新建批次
            for r in rows:
                if str(r[2]) == str(run_date):
                    print("[ready] 已有同数据日批次 run=%s status=%s，跳过（FORCE_NEW_RUN 可重建）"
                          % (r[0], r[1]))
                    return r[0]
        rid = "%s_01" % sched
        if rows:
            rid = "%s_%02d" % (sched, len(rows) + 1)
        note = "created by %s" % self.workflow
        if run_date != shift_date(sched, -1):
            note += " (回溯数据日 %s)" % run_date
        self.q("insert into " + self.runs + " (run_id, run_date, status, note) "
               "values (%s,%s,'RUNNING',%s) on conflict (run_id) do nothing",
               (rid, run_date, note))
        return rid

    def copy_tasks(self, run_id, run_date):
        # runner 表每天整体覆盖：只保留当前这一批，历史在 runs 表里
        self.q("truncate table " + self.tasks + " restart identity")
        n = self.q(
            "insert into " + self.tasks + " (value, state, run_id, task_key, node_no, task_type, "
            "template_paths, output_tables, input_tables, deps_by, max_retries, "
            "payload, extra_desc, run_policy, created_at) "
            "select %s || '__' || task_key, 'PENDING', %s, task_key, node_no, task_type, "
            "template_paths, output_tables, input_tables, deps_by, max_retry, "
            "jsonb_build_object('params', params, 'run_date', %s), "
            "task_name || ' [' || %s || ']', coalesce(run_policy, 0), now() "
            "from " + self.tpl + " where enabled on conflict (value) do nothing",
            (run_id, run_id, run_date, run_id))
        return n

    def derive_deps(self, run_id):
        self.q(
            "update " + self.tasks + " t set deps = ("
            " select array_agg(distinct p.task_id) from " + self.tasks + " p "
            " where p.run_id=t.run_id and p.task_id<>t.task_id and exists ("
            "   select 1 from unnest(string_to_array(replace(lower(p.output_tables),' ',''),',')) o "
            "   where o<>'' and o = any(string_to_array(replace(lower(t.input_tables),' ',''),','))"
            " )) where t.run_id=%s and t.deps_by=1", (run_id,))
        self.q("update " + self.tasks + " set deps=null where run_id=%s and deps_by in (0,2)",
               (run_id,))
        self.q(
            "update " + self.tasks + " t set deps = ("
            " select array_agg(p.task_id) from " + self.tasks + " p join " + self.tpl
            + " x on x.task_key=p.task_key "
            " where p.run_id=t.run_id and x.task_key = any(("
            "   select unnest(depends_on) from " + self.tpl + " y where y.task_key=t.task_key))"
            " ) where t.run_id=%s and exists (select 1 from " + self.tpl + " z "
            " where z.task_key=t.task_key and cardinality(z.depends_on)>0)", (run_id,))
        self.q(
            "update " + self.tasks + " t set state='BLOCKED', block_type='error', "
            "block_reason='输出表冲突: ' || t.output_tables "
            "where t.run_id=%s and exists ("
            " select 1 from " + self.tasks + " p where p.run_id=t.run_id and p.task_id<>t.task_id "
            " and exists (select 1 from unnest(string_to_array(replace(lower(p.output_tables),' ',''),',')) o "
            "  where o<>'' and o = any(string_to_array(replace(lower(t.output_tables),' ',''),','))))",
            (run_id,))

    # ---------- 源表到达检查（前置节点，所有任务都等它） ----------
    def inject_precheck(self, run_id, run_date):
        if not self.precheck_template:
            return
        ext = self.q(
            "select string_agg(distinct btrim(x), ',') from ("
            " select btrim(x) x from " + self.tpl + " y, unnest(string_to_array(y.input_tables, ',')) x"
            " where btrim(x) <> '' and not exists ("
            "   select 1 from " + self.tpl + " z, unnest(string_to_array(z.output_tables, ',')) o"
            "   where lower(btrim(o)) = lower(btrim(x)))) a", fetch=True)
        tables = (ext[0][0] if ext and ext[0][0] else "")
        if not tables:
            print("[ready] 无外部依赖表，跳过 precheck")
            return
        expect = shift_date(run_date, self.precheck_offset_days)
        self.q(
            "insert into " + self.tasks + " (value, state, run_id, task_key, node_no, task_type, "
            "template_paths, output_tables, input_tables, deps_by, max_retries, priority, "
            "payload, extra_desc, created_at) "
            "values (%s,'PENDING',%s,'precheck',0,'py',%s,'',%s,0,0,%s,"
            " jsonb_build_object('params', jsonb_build_object('expect_ds', %s), 'run_date', %s),"
            " %s, now()) on conflict (value) do nothing",
            (run_id + "__precheck", run_id, self.precheck_template, tables,
             self.precheck_priority, expect, run_date,
             "源表到达检查 [" + run_id + "]"))
        self.q(
            "update " + self.tasks + " t set deps = "
            "coalesce(t.deps, array[]::integer[]) || "
            "(select task_id from " + self.tasks + " p where p.run_id=%s and p.task_key='precheck') "
            "where t.run_id=%s and t.deps_by=1 and t.task_key<>'precheck'", (run_id, run_id))
        print("[ready] precheck 已注入，expect_ds=%s，外部表=%s" % (expect, tables[:300]))

    # ---------- run_policy：本批次不跑的任务直接置 COMPLETED ----------
    def apply_policy(self, run_id, run_date):
        """按 tpl.run_policy 判定：本批次该跳过的任务直接 COMPLETED，下游依赖照常满足。

        必须在 copy_tasks 之后调用；保留行（删了下游 deps 会断）。
        """
        rows = self.q("select task_key, coalesce(run_policy,0) from " + self.tpl
                      + " where enabled", fetch=True)
        skipped = []
        for key, pol in rows:
            why = skip_reason(pol, run_date)
            if why:
                skipped.append((key, pol, why))
                self.q("update " + self.tasks + " set state='COMPLETED', block_type='skipped', "
                       "block_reason=%s, start_time=coalesce(start_time, now()), end_time=now() "
                       "where run_id=%s and task_key=%s and state='PENDING'",
                       ("run_policy=%s: %s" % (pol, why), run_id, key))
        if skipped:
            print("[ready] run_policy 跳过 %d 个任务: %s"
                  % (len(skipped), ", ".join(k for k, _, _ in skipped)))
        return skipped

    # ---------- 状态推进 ----------
    def tick(self, run_id):
        tick(self.conn, self.tasks, run_id)

    def summary(self, run_id):
        return self.q("select state, count(*) from " + self.tasks
                      + " where run_id=%s group by state", (run_id,), True)

    def finish_status(self, run_id):
        rows = dict(self.summary(run_id))
        active = sum(v for k, v in rows.items() if k in ACTIVE)
        if active:
            return None
        bad = rows.get("FAILED", 0) + rows.get("BLOCKED", 0)
        st = "BLOCKED" if bad else "DONE"
        self.q("update " + self.runs + " set status=%s, finished_at=now() where run_id=%s",
               (st, run_id))
        return st

    def alert(self, run_id, status):
        """阻塞/空闲收尾告警：写 vic_email2，由 Superset 计划发信。"""
        alert_blocked(self.conn, self.tasks, run_id, self.workflow, status)

    def monitor(self, run_id):
        last = None
        idle = 0
        while True:
            self.tick(run_id)
            time.sleep(self.poll)
            st = self.finish_status(run_id)
            cur = str(self.summary(run_id))
            if st:
                print("[ready] %s -> %s %s" % (run_id, st, cur))
                if st == "BLOCKED":
                    self.alert(run_id, st)
                    return 1
                return 0
            if cur == last:
                idle += self.poll
            else:
                idle = 0
                last = cur
            print("[ready] %s %s" % (run_id, cur))
            if idle >= self.idle_exit:
                print("[ready] %d 秒无状态变化，退出（IDLE_EXIT 可调整）" % idle)
                self.alert(run_id, "IDLE")
                return 1
