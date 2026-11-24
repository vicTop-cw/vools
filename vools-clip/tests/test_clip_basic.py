# -*- coding: utf-8 -*-
"""vools-clip 骨架验收（T0.9.1 / A9.1 / A9.5）。"""
import ast
import os
import subprocess
import sys

import pytest

_PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CORE = os.path.dirname(_PKG)


def test_a9_1_import_in_dev_mode():
    """开发态 import vools.clip.task/deploy/vault；无 pyspark/pandas。"""
    code = (
        "import sys\n"
        "sys.path.insert(0, %r)\n"
        "sys.path.insert(0, %r)\n"
        "from vools.clip import task, deploy, vault\n"
        "assert task.TaskBuilder and deploy.put and vault.get\n"
        "assert 'pyspark' not in sys.modules\n"
        "assert 'pandas' not in sys.modules\n"
        "print('ok')\n" % (_PKG, _CORE))
    env = dict(os.environ)
    env["PYTHONPATH"] = _PKG + os.pathsep + _CORE
    out = subprocess.check_output([sys.executable, "-c", code], env=env)
    assert b"ok" in out


def test_a9_1_pyproject_declares_core_dependency():
    with open(os.path.join(_PKG, "pyproject.toml"), "r", encoding="utf-8") as f:
        txt = f.read()
    assert 'name = "vools-clip"' in txt
    assert "vools>=0.7.9" in txt


def test_a9_5_no_hardcoded_paths():
    banned = ("D:/work/Clip", "D:\\work\\Clip", "AAAAA/decos", "AAAAA\\decos")
    root = os.path.join(_PKG, "vools", "clip")
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for name in files:
            if not name.endswith(".py"):
                continue
            with open(os.path.join(dirpath, name), "r", encoding="utf-8") as f:
                src = f.read()
            for literal in banned:
                assert literal not in src, "%s contains %s" % (name, literal)


def _assert_py36_safe_source(src, label):
    tree = ast.parse(src, label)
    named_expr = getattr(ast, "NamedExpr", None)
    for node in ast.walk(tree):
        assert not isinstance(node, ast.JoinedStr), label + ": f-string"
        if named_expr is not None:
            assert not isinstance(node, named_expr), label + ": walrus"


def test_py36_safe_clip_sources():
    root = os.path.join(_PKG, "vools", "clip")
    for name in os.listdir(root):
        if name.endswith(".py"):
            with open(os.path.join(root, name), "r", encoding="utf-8") as f:
                _assert_py36_safe_source(f.read(), name)
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "test_clip_basic.py"),
              "r", encoding="utf-8") as f:
        _assert_py36_safe_source(f.read(), "test_clip_basic.py")
