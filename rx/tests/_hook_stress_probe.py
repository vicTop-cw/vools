# -*- coding: utf-8 -*-
"""钩子卸载压测探针（PLAN_ecosystem_fix_20261215 §4.1）。

用法：
    python _hook_stress_probe.py                    # 单次：装/收 键盘+鼠标各一次
    python _hook_stress_probe.py --serial 100       # 串行 100 个子进程，统计退出码
    python _hook_stress_probe.py --concurrent 8 --rounds 20   # 8 并发 × 20 轮

判据（§4.1）：退出码 0 且最后一条 [mark] 是 `kb stopped`；非零即记
hex(rc) + 最后 [mark] + faulthandler 栈。

设计：每次「一轮」都在**独立子进程**里跑（`--_once`），因为要判定的正是
进程退出码 —— 0xC0000005 只在进程级可见，进程内 try/except 抓不到。
"""
import argparse
import faulthandler
import os
import subprocess
import sys
import time

_THIS = os.path.abspath(__file__)


def _once() -> int:
    """单轮：装 → 睡 1s → 收（先鼠标后键盘，与 §4.1 一致）。"""
    faulthandler.enable(all_threads=True)

    def mark(s):
        sys.stderr.write("[mark] %s\n" % s)
        sys.stderr.flush()

    from vools.reactive.monitoring.keyboard import KeyboardDispatcher
    from vools.reactive.monitoring.mouse import MouseDispatcher

    mark("import")
    kb = KeyboardDispatcher(filter_self=True)
    kb.start()
    mark("kb started")
    m = MouseDispatcher(filter_self=True)
    m.start()
    mark("mouse started")
    time.sleep(1.0)
    mark("slept")
    m.stop()
    mark("mouse stopped")
    kb.stop()
    mark("kb stopped")
    return 0


def _last_mark(stderr_text: str) -> str:
    marks = [ln for ln in (stderr_text or "").splitlines() if ln.startswith("[mark] ")]
    return marks[-1] if marks else "(none)"


def _run_one(timeout: float = 60.0) -> dict:
    env = dict(os.environ)
    # 探针自身要能看到 rx 与主包（仓内直跑）
    root = os.path.dirname(os.path.dirname(os.path.dirname(_THIS)))
    paths = [os.path.join(root, "rx"), root]
    old = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = os.pathsep.join(paths + ([old] if old else []))
    env["PYTHONIOENCODING"] = "utf-8"
    t0 = time.time()
    p = subprocess.run([sys.executable, _THIS, "--_once"],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env, timeout=timeout)
    return {
        "rc": p.returncode,
        "hex": hex(p.returncode & 0xFFFFFFFF),
        "last_mark": _last_mark(p.stderr),
        "secs": round(time.time() - t0, 2),
        "tail": (p.stderr or "").strip().splitlines()[-6:],
    }


def _spawn_batch(n: int, timeout: float = 60.0) -> list:
    env = dict(os.environ)
    root = os.path.dirname(os.path.dirname(os.path.dirname(_THIS)))
    paths = [os.path.join(root, "rx"), root]
    old = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = os.pathsep.join(paths + ([old] if old else []))
    env["PYTHONIOENCODING"] = "utf-8"
    procs = [subprocess.Popen([sys.executable, _THIS, "--_once"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, encoding="utf-8", errors="replace",
                              env=env) for _ in range(n)]
    out = []
    for p in procs:
        try:
            _o, err = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            p.kill()
            _o, err = p.communicate()
            out.append({"rc": -9, "hex": "timeout", "last_mark": "(timeout)",
                        "secs": timeout, "tail": []})
            continue
        out.append({"rc": p.returncode, "hex": hex(p.returncode & 0xFFFFFFFF),
                    "last_mark": _last_mark(err), "secs": 0, "tail": []})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="vools 键鼠钩子卸载压测探针")
    ap.add_argument("--_once", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--serial", type=int, default=0, help="串行子进程轮数")
    ap.add_argument("--concurrent", type=int, default=0, help="并发度")
    ap.add_argument("--rounds", type=int, default=1, help="并发轮数")
    args = ap.parse_args(argv)

    if args._once:
        return _once()

    if args.concurrent:
        bad = []
        total = args.concurrent * args.rounds
        for r in range(1, args.rounds + 1):
            res = _spawn_batch(args.concurrent)
            bad += [x for x in res if x["rc"] != 0]
            print("round %d/%d: ok=%d bad=%d" % (
                r, args.rounds, sum(1 for x in res if x["rc"] == 0), len(bad)),
                flush=True)
        print("CONCURRENT %d x %d -> total=%d bad=%d"
              % (args.concurrent, args.rounds, total, len(bad)))
        for x in bad[:10]:
            print("  BAD rc=%s last=%s" % (x["hex"], x["last_mark"]))
        return 0 if not bad else 1

    n = args.serial or 1
    bad = []
    for i in range(1, n + 1):
        x = _run_one()
        if x["rc"] != 0:
            bad.append(x)
            print("  [%d/%d] BAD rc=%s last=%s" % (i, n, x["hex"], x["last_mark"]),
                  flush=True)
            for ln in x["tail"]:
                print("      " + ln)
    print("SERIAL %d -> ok=%d bad=%d" % (n, n - len(bad), len(bad)))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())