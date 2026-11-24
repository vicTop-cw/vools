# -*- coding: utf-8 -*-
"""A9.6 判据：vools-clip wheel 解压式安装到 p0（不调用 pip install）。

验证三点：
1) wheel 解压到临时 decos 目录（unzip -d 等价），import vools.clip 成功；
2) import 的 vools/clip 来自解压目录，而非源码树/editable 安装（隔离 sys.path）；
3) 安装前后 pip list（pip freeze）逐行完全一致 —— 证明"不覆盖现有环境"。

py3.6 兼容：无 f-string / walrus / capture_output。
用法：python check_wheel_unzip_install.py <wheel-path>
"""
from __future__ import print_function

import os
import subprocess
import sys
import tempfile
import zipfile


def pip_freeze(py):
    """返回 pip freeze 逐行列表（清 env 由外层 runner 保证）。"""
    out = subprocess.check_output([py, "-m", "pip", "freeze"])
    if not isinstance(out, str):
        out = out.decode("utf-8", "replace")
    return [ln for ln in out.splitlines() if ln.strip()]


def main(argv):
    if len(argv) < 1:
        print("usage: check_wheel_unzip_install.py <wheel-path>")
        return 2
    wheel = os.path.abspath(argv[0])
    if not os.path.isfile(wheel):
        print("wheel not found: " + wheel)
        return 2

    py = sys.executable
    before = pip_freeze(py)

    decos = tempfile.mkdtemp(prefix="vools-clip-decos-")
    try:
        with zipfile.ZipFile(wheel) as zf:
            names = zf.namelist()
            bad = [n for n in names if "__pycache__" in n]
            if bad:
                print("FAIL: wheel 含 __pycache__: " + repr(bad))
                return 3
            zf.extractall(decos)

        # 隔离：清 PYTHONPATH，只保留解压目录，禁止从源码树/editable 命中 vools.clip。
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)
        env["PYTHONPATH"] = decos
        probe = (
            "import sys, vools.clip, vools.clip.task, vools.clip.deploy, "
            "vools.clip.vault, vools.clip.channel, vools.clip.codec;"
            "print('CLIP_FROM=' + vools.clip.__file__);"
            "print('NS=' + str(len(vools.__path__)))"
        )
        out = subprocess.check_output([py, "-c", probe], env=env)
        if not isinstance(out, str):
            out = out.decode("utf-8", "replace")
        lines = [ln for ln in out.splitlines() if ln.strip()]
        clip_from = ""
        for ln in lines:
            if ln.startswith("CLIP_FROM="):
                clip_from = ln.split("=", 1)[1]
        norm_decos = os.path.normcase(os.path.abspath(decos))
        norm_from = os.path.normcase(os.path.abspath(clip_from))
        if not clip_from or not norm_from.startswith(norm_decos):
            print("FAIL: vools.clip 未从解压目录导入: " + repr(clip_from))
            return 4

        after = pip_freeze(py)
        if before != after:
            print("FAIL: pip list 前后不一致")
            print("BEFORE=" + repr(before))
            print("AFTER=" + repr(after))
            return 5

        print("OK A9.6: wheel 解压安装成功，不依赖 pip install")
        print("WHEEL=" + wheel)
        print("CLIP_FROM=" + clip_from)
        print("PIP_FREEZE_LINES=" + str(len(before)) + " (before==after)")
        return 0
    finally:
        import shutil
        shutil.rmtree(decos, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
