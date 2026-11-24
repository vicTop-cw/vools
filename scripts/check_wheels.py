# -*- coding: utf-8 -*-
"""A7.1 判据：p0 构建产出 vools-*.whl / vools_pyk-*.whl，无 __pycache__。

附带一致性：wheel 内 victor 零命中（A7.5 全局口径），关键模块成员齐全。

用法：python scripts/check_wheels.py <vools.whl> <vools_pyk.whl>
"""
from __future__ import print_function

import os
import sys
import zipfile


def inspect(wheel, must_have, label):
    if not os.path.isfile(wheel):
        print("FAIL: %s wheel 不存在: %s" % (label, wheel))
        return None
    with zipfile.ZipFile(wheel) as zf:
        names = zf.namelist()
        pyc = [n for n in names if "__pycache__" in n or n.endswith(".pyc")]
        if pyc:
            print("FAIL: %s wheel 含 __pycache__/pyc: %s" % (label, pyc[:8]))
            return None
        # victor 零命中
        hits = []
        for n in names:
            try:
                t = zf.read(n).decode("utf-8")
            except (UnicodeDecodeError, KeyError):
                continue
            if "victor" in t.lower():
                hits.append(n)
        if hits:
            print("FAIL: %s wheel 含 victor: %s" % (label, hits[:8]))
            return None
        missing = [m for m in must_have if m not in names]
        if missing:
            print("FAIL: %s wheel 缺关键成员: %s" % (label, missing))
            return None
        return len(names)


def main(argv):
    if len(argv) < 2:
        print("usage: check_wheels.py <vools.whl> <vools_pyk.whl>")
        return 2
    vools_wheel, pyk_wheel = argv[0], argv[1]
    n1 = inspect(
        vools_wheel,
        ["vools/__init__.py", "vools/data/pack.py", "vools/sql/vsql/__init__.py"],
        "vools",
    )
    n2 = inspect(
        pyk_wheel,
        ["vools/pyk/__init__.py", "vools/pyk/vkit.py", "vools/pyk/configs.py"],
        "vools_pyk",
    )
    if n1 is None or n2 is None:
        return 3
    print("OK A7.1: 两 wheel 构建成功，无 __pycache__，victor 零命中，关键成员齐全")
    print("VOOLS_WHEEL=" + os.path.abspath(vools_wheel) + " members=" + str(n1))
    print("PYK_WHEEL=" + os.path.abspath(pyk_wheel) + " members=" + str(n2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
