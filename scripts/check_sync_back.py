# -*- coding: utf-8 -*-
"""A8.1 判据：回灌清单存在且覆盖 W1–W6 全部模块。

检查 sync-back.md：
1) 文件存在且非空；
2) 含 W1..W6 六个工作项标识；
3) 每个工作项对应的 vools 新落点路径在清单中被提及，且文件真实存在。

py3.6 兼容。用法：python scripts/check_sync_back.py [repo_root]
"""
from __future__ import print_function

import os
import sys

REQUIRED = {
    "W1": ["vools/data/pack.py"],
    "W2": ["vools/sql/vsql/runtime.py"],
    "W3": ["vkit.py"],
    "W4": ["tb_meta.py"],
    "W5": ["look_upon.py", "vools/db/look_upon.py"],
    "W6": ["json_udfs.py"],
}
DOC = "fist-mbt/docs/sync-back.md"


def main(argv):
    root = os.path.abspath(argv[0]) if argv else os.getcwd()
    doc = os.path.join(root, DOC)
    if not os.path.isfile(doc):
        print("FAIL: 回灌清单不存在: " + doc)
        return 2
    with open(doc, "r", encoding="utf-8") as fh:
        text = fh.read()
    if len(text.strip()) < 100:
        print("FAIL: 回灌清单内容过短")
        return 2

    errors = []
    for wk, pats in REQUIRED.items():
        if wk not in text:
            errors.append("清单缺工作项标识 " + wk)
        for pat in pats:
            # 清单需提及落点路径/文件名
            base = os.path.basename(pat)
            if base not in text and pat not in text:
                errors.append("清单未提及落点 " + pat)
            # 落点文件真实存在（vools 根 或 pyk 子包）
            candidates = [
                os.path.join(root, pat),
                os.path.join(root, "pyk", "vools", "pyk", base),
                os.path.join(root, "vools", "sql", "vsql", base),
                os.path.join(root, "vools", "db", base),
            ]
            if not any(os.path.isfile(c) for c in candidates):
                errors.append("落点文件不存在 " + pat)

    if errors:
        print("FAIL A8.1: " + "; ".join(errors))
        return 3
    print("OK A8.1: 回灌清单存在，覆盖 W1-W6 全部模块且落点真实")
    print("DOC=" + doc)
    print("MODULES=" + ",".join(sorted(REQUIRED)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
