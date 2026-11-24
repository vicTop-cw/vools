# -*- coding: utf-8 -*-
"""A7.4 冒烟：pack round-trip / vsql compile / vkit ds_range，均不依赖 PG 凭据。

运行场景：
- 开发树：`python scripts/smoke.py`（自动把仓库根与 pyk/ 放入 sys.path）；
- p3 解压式部署：vools / vools-pyk 分别解压到 decos 目录，用环境变量
  VOOLS_DECOS / PYK_DECOS 指向它们（两者可同一目录）。

py3.6 兼容：无 f-string / walrus / capture_output；不 import pyspark / pandas。
"""
from __future__ import print_function

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)

# 源码/解压落点注入（前置，优先级高于站点包）
for _p in (
    os.environ.get("VOOLS_DECOS") or REPO_ROOT,
    os.environ.get("PYK_DECOS") or os.path.join(REPO_ROOT, "pyk"),
):
    if _p and _p not in sys.path:
        sys.path.insert(0, _p)


def check_pack():
    from vools.data.pack import pack_bytes, unpack_rows
    raw = "hello\x00world".encode("utf-8")
    rows = pack_bytes(raw, "smoke.bin", task="smoke")
    got = unpack_rows(rows)
    assert got == raw, "pack round-trip 不一致: %r != %r" % (got, raw)
    return "pack round-trip OK (%d rows)" % len(rows)


def check_vsql():
    from vools.sql.vsql import compile_text, Runtime
    job = compile_text("--@var { A <- '20261101' ; }\nselect * from db.t where ds='${A}' ;\n")
    rt = Runtime(run_date="20261101", log=lambda *a, **k: None)
    out = job.emit_sql(rt)
    assert "ds='20261101'" in out, "vsql 变量替换失败: " + out
    return "vsql compile OK"


def check_vkit():
    from vools.pyk.vkit import ds_range
    days = ds_range("20240101", "20240103")
    assert days == ["20240101", "20240102", "20240103"], "ds_range 错误: %r" % days
    return "vkit ds_range OK"


def main():
    results = []
    results.append(check_pack())
    results.append(check_vsql())
    results.append(check_vkit())
    for line in results:
        print("[smoke] " + line)
    print("[smoke] ALL OK (%d checks)" % len(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
