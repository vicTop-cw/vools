# -*- coding: utf-8 -*-
"""vools.sql.backfill — 通用回溯执行器（G5，泛化自 Clip 临时脚本 run_backfill_label_1124.py）。

口径变更后的逐日回溯：给定一个 vsql 模板（内含 @loop），把 from_day ~ to_day
（含两端）逐日 yyyyMMdd 按该 @loop 声明的分隔符拼串注入 @loop 变量，一天一组任务。
loop_var 省略时取最外层 @loop 的变量（不要求 parallel_work_id）。

- 有 psycopg2 → vools.sql.vsql.parallel.run_parallel（PG 任务表 vic_vsql_tasks，
  多 engine 抢同一批、幂等复用）；
- 无 psycopg2 → _run_seq 顺序分片：读 WORKER_INDEX / TOTAL_WORKERS 环境变量，
  本进程只跑 groups[idx::total]，段间顺序执行（Linkis / 普通 shell 都可用）。

Linkis 兼容约定：禁 sys.exit；错误 raise RuntimeError；print 走 stderr。
Python 3.6 兼容：不用 f-string / 海象 / dataclasses。
"""
import argparse
import datetime
import os
import sys
import traceback

from .vsql import parallel as _par
from .vsql.parser import LoopNode, compile_file
from .vsql.runtime import default_runtime

__all__ = ["day_list", "run_backfill", "_run_seq", "main"]


def _find_loop(job, loop_var=None):
    """定位逐日注入所用的 @loop 节点。

    - loop_var 给定：按变量名精确匹配（支持多个 loop 的模板）。
    - loop_var 为 None：取最外层第一个 loop；parser 禁止嵌套 loop，
      故 job.nodes 里的 LoopNode 即最外层。找不到返回 None。
    """
    for n in job.nodes:
        if isinstance(n, LoopNode):
            if loop_var is None or n.var == loop_var:
                return n
    return None


def _log_stderr(msg):
    sys.stderr.write("[vsql-bf] " + msg + "\n")
    sys.stderr.flush()


def day_list(from_day, to_day):
    """[from_day, to_day] 闭区间逐日 yyyyMMdd 列表；区间反着给直接报错（静默空跑会误导）。"""
    d = datetime.datetime.strptime(str(from_day), "%Y%m%d")
    end = datetime.datetime.strptime(str(to_day), "%Y%m%d")
    if d > end:
        raise ValueError("from_day %s 晚于 to_day %s" % (from_day, to_day))
    out = []
    while d <= end:
        out.append(d.strftime("%Y%m%d"))
        d += datetime.timedelta(days=1)
    return out


def _run_seq(job, rt, ctx, log=None, check=False, dry_run=False):
    """无 psycopg2 的顺序回退：按 WORKER_INDEX / TOTAL_WORKERS 环境变量分片。

    分片粒度 = 一次循环迭代（job.groups），本进程只跑 groups[idx::total]；
    段间顺序执行，单个分组失败不中断分片（错误打印到 stderr，收尾由调用方
    统一 raise RuntimeError）。返回与 run_parallel 同构的结果 dict。
    """
    log = log or _log_stderr
    total = int(os.environ.get("TOTAL_WORKERS", "1") or 1)
    idx = int(os.environ.get("WORKER_INDEX", "0") or 0)
    if total < 1:
        raise RuntimeError("TOTAL_WORKERS 必须 >= 1（当前 %d）" % total)
    if idx < 0 or idx >= total:
        raise RuntimeError("WORKER_INDEX 必须在 [0, TOTAL_WORKERS) 内（当前 %d/%d）"
                           % (idx, total))
    groups = job.groups(ctx)
    mine = groups[idx::total]
    log("seq 模式：%d 组中本 worker(%d/%d) 分到 %d 组"
        % (len(groups), idx, total, len(mine)))

    states = {"COMPLETED": 0, "FAILED": 0}
    fails = []
    idx0 = 0
    for gi, (vals, segs) in enumerate(mine, 1):
        name = ",".join(["%s=%s" % (k, vals[k]) for k in sorted(vals)]) or ("seg%d" % gi)
        n = 0
        try:
            for k, seg in enumerate(segs, 1):
                kind, cnt = job._exec_one(rt, ctx, seg, vals, check, dry_run,
                                          {}, log, idx0 + k)
                if kind == "ok":
                    n += cnt
            states["COMPLETED"] += 1
            log("完成 %s（%d 条语句）" % (name, n))
        except Exception as e:
            err = traceback.format_exc()[-6000:]
            states["FAILED"] += 1
            fails.append((name, err))
            log("失败 %s：%s" % (name, str(e)[:200]))
        idx0 += len(segs)

    for name, err in fails:
        log("失败明细 %s：%s" % (name, err.replace("\n", " ")[:200]))
    return {"items": len(mine), "states": states, "failed": len(fails),
            "total_groups": len(groups), "worker": "%d/%d" % (idx, total)}


def run_backfill(tpl_path, from_day, to_day, engine_id=None, ctx=None,
                 loop_var=None, poll=20, stale_min=30, log=None,
                 check=False, dry_run=False):
    """通用回溯主入口。

    - tpl_path:  vsql 模板路径（@loop 变量逐日取值；并行模式声明 parallel_work_id）
    - from_day / to_day: 数据日闭区间 yyyyMMdd
    - engine_id: 并行模式 engine 标识；None 时 auto_engine_id()（host-pid）
    - ctx:       已就绪的变量上下文（须含 lazy 文件变量内容，即 job.eval_vars(rt)
                 的产物）；None 时内部自己 eval
    - loop_var:  @loop 变量名；None 时取最外层 @loop 的变量（单 loop 模板够用）
    - poll / stale_min / check / dry_run / log: 透传执行层

    任一分组 FAILED → 打印明细后 raise RuntimeError（Linkis 兼容，不用 sys.exit）。
    """
    log = log or _log_stderr
    days = day_list(from_day, to_day)
    job = compile_file(tpl_path)
    rt = default_runtime(run_date=days[-1], log=lambda m: None)
    if ctx is None:
        ctx = job.eval_vars(rt)
    # 关键：不能用 parallel_loop() 推断——它只认声明 parallel_work_id 的 loop，
    # 普通单 loop 模板会返回 None 导致静默不注入（只跑模板默认值一天）。
    lp = _find_loop(job, loop_var)
    if loop_var is None:
        if lp is None:
            raise RuntimeError(
                "模板 %s 没有 @loop，无法自动推断逐日变量；请用 --loop-var 指定"
                % tpl_path)
        loop_var = lp.var
    elif lp is None:
        raise RuntimeError("@loop 变量 %s 在模板 %s 中不存在" % (loop_var, tpl_path))
    # 逐日值必须按该 loop 声明的分隔符拼接：iterate() 按 loop.sep 切分，
    # 硬编码逗号会让 @loop d(d,'|') 之类模板把整串当成单日。
    sep = lp.sep or ","
    ctx.put(loop_var, sep.join(days))
    run_key = job.run_key(ctx)
    log("run_backfill %s ~ %s 共 %d 天 run_key=%s"
        % (from_day, to_day, len(days), run_key[:12]))

    # 运行期读 _par._psycopg2（而非 import 时拷贝）：测试 mock 缺依赖才生效
    if _par._psycopg2 is not None:
        r = _par.run_parallel(job, rt, run_key, engine_id or _par.auto_engine_id(),
                              ctx=ctx, check=check, dry_run=dry_run,
                              poll=poll, stale_min=stale_min, log=log)
        r["mode"] = "parallel"
    else:
        r = _run_seq(job, rt, ctx, log=log, check=check, dry_run=dry_run)
        r["run_key"] = run_key
        r["mode"] = "seq"

    if r.get("failed"):
        raise RuntimeError("backfill 完成但有 %d 个分组失败（明细见上方 stderr 日志）"
                           % r["failed"])
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(description="vsql 通用回溯执行器（逐日 backfill）")
    ap.add_argument("tpl", help="vsql 模板路径（内含 @loop）")
    ap.add_argument("--from-day", required=True, help="数据日起（含，yyyyMMdd）")
    ap.add_argument("--to-day", required=True, help="数据日止（含，yyyyMMdd）")
    ap.add_argument("--engine-id", default=None, help="engine 标识（默认 host-pid）")
    ap.add_argument("--loop-var", default=None,
                    help="@loop 变量名（默认取最外层 @loop 的变量）")
    ap.add_argument("--poll", type=int, default=20, help="并行模式轮询间隔秒")
    ap.add_argument("--stale-min", type=int, default=30, help="无心跳回收阈值分")
    ap.add_argument("--dry-run", action="store_true", help="只渲染不执行")
    args = ap.parse_args(argv)
    log = _log_stderr
    log("engine=%s %s ~ %s %s" % (args.engine_id or "(auto)", args.from_day,
                                  args.to_day, args.tpl))
    run_backfill(args.tpl, args.from_day, args.to_day, engine_id=args.engine_id,
                 loop_var=args.loop_var, poll=args.poll, stale_min=args.stale_min,
                 log=log, dry_run=args.dry_run)
    return 0
