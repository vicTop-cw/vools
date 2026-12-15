# -*- coding: utf-8 -*-
"""W2 回归 — GoRuntime 的 GOCACHE/GOTMPDIR 兜底（PLAN_ecosystem_fix_20261215）。

修前实测（清空 GOCACHE/GOTMPDIR/LOCALAPPDATA/APPDATA）：
    rc=1
    stderr='编译失败: build cache is required, but could not be located:
            GOCACHE is not defined and %LocalAppData% is not defined'

修后同口径：rc=0 / stdout 含 hello_go（冷缓存首次构建 ~67s，故 120s 构建上限仍够用）。

Go 未安装时按本仓现有约定 skip（本仓无 SKIPS.md 账本）。
"""
import os
import shutil

import pytest

from vools.actus import runtimes as R

pytestmark = pytest.mark.integration

_GO = shutil.which("go")


def test_build_go_env_fills_defaults(monkeypatch):
    """缺省补 GOCACHE/GOTMPDIR，且不注入 CGO_ENABLED（纯 go build 路径）。"""
    monkeypatch.delenv("GOCACHE", raising=False)
    monkeypatch.delenv("GOTMPDIR", raising=False)
    env = R._build_go_env(dict(os.environ))
    assert env["GOCACHE"], "GOCACHE 必须有兜底值"
    assert env["GOTMPDIR"], "GOTMPDIR 必须有兜底值"
    assert "vools-go-cache" in env["GOCACHE"]
    assert "CGO_ENABLED" not in env, "GoRuntime 走纯 go build，不应注入 cgo 开关"


def test_build_go_env_keeps_user_values(monkeypatch):
    """用户显式值不许被覆盖。"""
    monkeypatch.setenv("GOCACHE", r"C:\custom\gocache")
    monkeypatch.setenv("GOTMPDIR", r"C:\custom\gotmp")
    env = R._build_go_env(dict(os.environ))
    assert env["GOCACHE"] == r"C:\custom\gocache"
    assert env["GOTMPDIR"] == r"C:\custom\gotmp"


@pytest.mark.skipif(_GO is None, reason="[dep] go 未安装：W2 真编译验证需要 go")
def test_go_runtime_executes_without_gocache(monkeypatch):
    """清空 GOCACHE/GOTMPDIR/LOCALAPPDATA/APPDATA 后真编译执行（修前必红）。"""
    for k in ("GOCACHE", "GOTMPDIR", "LOCALAPPDATA", "APPDATA"):
        monkeypatch.delenv(k, raising=False)
    code = 'package main\nimport "fmt"\nfunc main(){fmt.Println("hello_go")}'
    out, err, rc = R.GoRuntime().execute(code, {})
    assert rc == 0, "修前此断言红：rc=1 + 'build cache is required...'\nstderr=%r" % (err,)
    assert "hello_go" in out