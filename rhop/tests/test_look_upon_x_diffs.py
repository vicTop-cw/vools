# -*- coding: utf-8 -*-
"""look_upon_x 差异核对测试（T0.4.2）：逐符号签名比对 + PG_KWARGS 分支。

真源 D:/work/Clip/Jump/common/look_upon_x.py 只读加载（不存在则 skip）；
落点 vools.db.look_upon 用 fake connection_factory 验证，无真 PG。
"""

import inspect
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, r'E:\IDEProjects\AI\vools')
sys.path.insert(0, r'E:\IDEProjects\AI\vools\rhop')

from vools.db import look_upon as lu  # noqa: E402

_SRC = r"D:\work\Clip\Jump\common\look_upon_x.py"

pytestmark = pytest.mark.skipif(not os.path.isfile(_SRC),
                                reason="Clip 真源不在本机（D:/work/Clip）")


def _load_src():
    import importlib.util
    spec = importlib.util.spec_from_file_location("_clip_look_upon_x_src", _SRC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _sig(obj, name):
    return str(inspect.signature(getattr(obj, name)))


def test_public_symbol_coverage():
    src = _load_src()
    # 真源公开符号在落点的覆盖情况（CLI 面除外：_make_backend/main 不搬）
    missing = [n for n in ("LookUponX", "PgBackend", "JdbcBackend", "TaskFunctionError",
                           "default_backend", "SCHEMA_SQL", "ALTER_SQL", "ACTIVE_STATES",
                           "TASK_TABLE_P2", "TASK_TABLE_P3", "PG_DSN", "PG_KWARGS")
               if not hasattr(lu, n)]
    assert not missing, "落点缺符号: %s" % missing
    cli_only = [n for n in ("_make_backend", "main") if not hasattr(lu, n)]
    assert cli_only == ["_make_backend", "main"]  # CLI/运行面按判据不搬


def _normalize_params(sig_str):
    """参数列表归一化：**kw 视为可排在任意位置的尾巴。"""
    params = sig_str.strip(")").strip("(").split(", ")
    pos = [p for p in params if not p.startswith("**")]
    kw = [p for p in params if p.startswith("**")]
    return pos, kw


def _assert_prefix(got, want, label):
    got_pos, got_kw = _normalize_params(got)
    want_pos, want_kw = _normalize_params(want)
    assert got_pos[:len(want_pos)] == want_pos, \
        "%s 位置参数漂移:\n 真源=%s\n 落点=%s" % (label, want, got)
    extra = got_pos[len(want_pos):]
    assert all("=" in p for p in extra), \
        "%s 追加参数必须带默认值: %s" % (label, extra)
    assert got_kw == want_kw, "%s **kw 漂移: 真源=%s 落点=%s" % (label, want, got)


def test_look_upon_x_signatures_match():
    src = _load_src()
    # 公开方法签名 1:1（落点允许**追加**尾部可选参数；参数名/顺序/默认值不得漂移）
    methods = ["__init__", "init_table", "add_tasks", "add_task", "status",
               "get_payload", "settled_unpushed", "mark_push_back", "tasks",
               "clean_stale_locks", "acquire", "execute_task", "run_forever"]
    for m in methods:
        _assert_prefix(_sig(lu.LookUponX, m), _sig(src.LookUponX, m),
                       "LookUponX.%s" % m)


def test_backend_signatures_match():
    src = _load_src()
    for cls, m in (("PgBackend", "__init__"), ("PgBackend", "execute"),
                   ("JdbcBackend", "__init__"), ("JdbcBackend", "execute")):
        _assert_prefix(_sig(getattr(lu, cls), m), _sig(getattr(src, cls), m),
                       "%s.%s" % (cls, m))


class _FakePConn(object):
    def query(self, sql, args):
        return []

    def execute(self, sql, args):
        return []

    def close(self):
        pass


def test_pg_kwargs_branch_active(monkeypatch):
    monkeypatch.setattr(lu, "PG_KWARGS", {"connect_timeout": 10})
    monkeypatch.setattr(lu, "PG_DSN", "host=h dbname=d")
    captured = {}

    def factory(**kw):
        captured.update(kw)
        return _FakePConn()

    b = lu.default_backend(connection_factory=factory)
    assert isinstance(b, lu.PgBackend)
    assert captured.get("connect_timeout") == 10
    assert captured.get("host") == "h"


def test_pg_kwargs_empty_keeps_env_path(monkeypatch):
    monkeypatch.setattr(lu, "PG_KWARGS", {})
    monkeypatch.setattr(lu, "PG_DSN", "")
    captured = {}

    def factory(**kw):
        captured.update(kw)
        return _FakePConn()

    b = lu.default_backend(connection_factory=factory)
    assert isinstance(b, lu.PgBackend)
    assert "connect_timeout" not in captured  # 空 PG_KWARGS 不注入任何 kw


def test_schema_sql_literal_unchanged():
    src = _load_src()
    assert lu.SCHEMA_SQL == src.SCHEMA_SQL
    assert lu.ALTER_SQL == src.ALTER_SQL
    assert lu.ACTIVE_STATES == src.ACTIVE_STATES
