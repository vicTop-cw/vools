# -*- coding: utf-8 -*-
"""packages/vsql 顶层分发镜像一致性（防再次漏同步）。

独立包是 vools/sql/vsql 的镜像；唯一有意差异是 emitter.py 改用包内
`_emitter_core`（p3 单文件 monolith 环境没有 vools.sql.core）。
"""
import os

import pytest


_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_SRC = os.path.join(_ROOT, "vools", "sql", "vsql")
_MIRROR = os.path.join(_ROOT, "packages", "vsql", "vsql")

_MIRRORED = [
    "__init__.py", "errors.py", "lint.py", "ordinals.py", "parallel.py",
    "parser.py", "plan.py", "plan_schema.md", "project.py", "runtime.py",
]


def _read(path):
    with open(path, "r", encoding="utf-8", newline="") as f:
        return f.read().replace("\r\n", "\n")


@pytest.mark.parametrize("name", _MIRRORED)
def test_vsql_shim_matches_library_source(name):
    assert _read(os.path.join(_SRC, name)) == _read(os.path.join(_MIRROR, name)), (
        "packages/vsql/vsql/%s 与 vools/sql/vsql/%s 漂移；"
        "同步后再构建顶层 vsql wheel" % (name, name))


def test_vsql_shim_emitter_uses_bundled_core():
    text = _read(os.path.join(_MIRROR, "emitter.py"))
    assert "from ._emitter_core import" in text
    assert "from vools.sql.core.emitter import" not in text


def test_vsql_shim_emitter_core_matches_core_source():
    core = os.path.join(_ROOT, "vools", "sql", "core", "emitter.py")
    assert _read(core) == _read(os.path.join(_MIRROR, "_emitter_core.py")), (
        "packages/vsql/vsql/_emitter_core.py 与 vools/sql/core/emitter.py 漂移；"
        "运行 scripts/sync_vsql_package.py --write 后重建 vsql wheel")
