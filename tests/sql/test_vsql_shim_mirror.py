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


def test_vsql_manifest_hashes_use_lf_canonical_text():
    """manifest 的 sha256/bytes 必须基于 LF 规范化文本，避免 CRLF/LF 平台漂移。"""
    import hashlib
    import json
    manifest_path = os.path.join(_ROOT, "packages", "vsql", "MIRROR_MANIFEST.json")
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    assert len(manifest["mirrored"]) == 11
    for entry in manifest["mirrored"]:
        for side in ("source", "mirror"):
            path = os.path.join(_ROOT, *entry[side].split("/"))
            canonical = _read(path).encode("utf-8")
            assert entry[side + "_sha256"] == hashlib.sha256(canonical).hexdigest(), entry[side]
        assert entry["bytes"] == len(_read(os.path.join(_ROOT, *entry["source"].split("/"))).encode("utf-8"))
