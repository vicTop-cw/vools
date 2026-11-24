# -*- coding: utf-8 -*-
"""轻量型 LookUponX / 双后端骨架单测（T0.5.2）。

本文件只验证搬迁与连接层适配；状态机行为链由 T0.5.3 覆盖。
运行口径：cd 仓库根 && python -m pytest vools/tests/test_look_upon_db.py
（py3.6 判据走清 env runner）
"""
import ast
import contextlib
import os
import subprocess
import sys

import pytest

from vools.db import look_upon as lux


def _src():
    with open(lux.__file__, "r", encoding="utf-8") as f:
        return f.read()


class FakePGConnection(object):
    """与 PostgreSQLConnection 同签名的假对象：只记录调用。"""

    last = None

    def __init__(self, host=None, port=None, user=None, password=None,
                 database=None, **kw):
        self.params = dict(host=host, port=port, user=user,
                           password=password, database=database, **kw)
        self.calls = []
        FakePGConnection.last = self

    def query(self, sql, params=None):
        self.calls.append(("query", sql, list(params or [])))
        return [(1,)]

    def execute(self, sql, params=None):
        self.calls.append(("execute", sql, list(params or [])))
        return None

    @contextlib.contextmanager
    def transaction(self):
        self.calls.append(("transaction",))
        yield None

    def close(self):
        self.calls.append(("close",))


class FakeResultSet(object):
    def getMetaData(self):
        return self

    def getColumnCount(self):
        return 2

    def next(self):
        if not getattr(self, "_done", False):
            self._done = True
            return True
        return False

    def getString(self, i):
        return {1: "v1", 2: "COMPLETED"}[i]


class FakeStatement(object):
    def __init__(self, has_result=False):
        self.has_result = has_result
        self.bound = []

    def setNull(self, i, t):
        self.bound.append((i, None))

    def setBoolean(self, i, v):
        self.bound.append((i, v))

    def setInt(self, i, v):
        self.bound.append((i, v))

    def setDouble(self, i, v):
        self.bound.append((i, v))

    def setString(self, i, v):
        self.bound.append((i, v))

    def execute(self):
        return self.has_result

    def executeUpdate(self):
        return 1

    def getResultSet(self):
        return FakeResultSet()

    def close(self):
        pass


class FakeJdbcConn(object):
    def __init__(self, has_result=False):
        self.has_result = has_result
        self.events = []

    def setAutoCommit(self, flag):
        self.events.append(("autocommit", flag))

    def prepareStatement(self, sql):
        self.events.append(("prepare", sql))
        return FakeStatement(self.has_result)

    def commit(self):
        self.events.append(("commit",))

    def rollback(self):
        self.events.append(("rollback",))

    def close(self):
        self.events.append(("close",))


# ==================== 无 pyspark / 可选 psycopg2 ====================

def test_import_without_pyspark():
    """子进程 import 不触碰 pyspark（真机无 Spark 即可用）。"""
    root = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(lux.__file__))))
    code = (
        "import sys\n"
        "sys.path.insert(0, %r)\n"
        "import vools.db.look_upon as m\n"
        "assert all(hasattr(m, n) for n in ('LookUponX','PgBackend','JdbcBackend'))\n"
        "assert 'pyspark' not in sys.modules, 'pyspark leaked'\n"
        "print('ok')\n" % root)
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    out = subprocess.check_output([sys.executable, "-c", code], env=env)
    assert b"ok" in out


def test_no_pyspark_import_in_source():
    tree = ast.parse(_src(), "look_upon.py")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all("pyspark" not in a.name for a in node.names)
        if isinstance(node, ast.ImportFrom):
            assert "pyspark" not in str(node.module)


def test_psycopg2_optional_with_clear_error(monkeypatch):
    monkeypatch.setattr(lux, "_psycopg2", None)
    with pytest.raises(RuntimeError) as exc:
        lux.PgBackend("dbname=x")
    assert "vools[pg]" in str(exc.value)


def test_pgbackend_reuses_postgresql_connection(monkeypatch):
    monkeypatch.setattr(lux, "_psycopg2", object())
    b = lux.PgBackend("dbname=demo user=u port=5432",
                      connection_factory=FakePGConnection)
    c = FakePGConnection.last
    assert c.params["database"] == "demo"
    assert c.params["user"] == "u" and c.params["port"] == 5432
    b.execute("SELECT value FROM t WHERE value = ?", ["v1"])
    assert c.calls[-1] == ("query", "SELECT value FROM t WHERE value = %s", ["v1"])
    b.execute("UPDATE t SET state=? WHERE value=?", ["DONE", "v1"])
    assert c.calls[-1][0] == "execute"
    assert "%s" in c.calls[-1][1]
    with b.transaction() as cur:
        assert cur is None
    assert c.calls[-1] == ("transaction",)


def test_jdbcbackend_protocol():
    conn = FakeJdbcConn(has_result=True)
    b = lux.JdbcBackend(conn)
    assert conn.events[0] == ("autocommit", False)
    rows = b.execute("SELECT 1", [1, None])
    assert rows == [("v1", "COMPLETED")]
    with b.transaction() as yielded:
        assert yielded is conn
    assert ("commit",) in conn.events


# ==================== 五项必须能力在 API 层齐备 ====================

def test_required_capabilities_present():
    api = set(name for name in dir(lux.LookUponX) if not name.startswith("__"))
    assert set(["acquire", "clean_stale_locks", "_renew_loop",
                "settled_unpushed", "mark_push_back", "execute_task",
                "run_forever"]).issubset(api)
    src = _src()
    assert "FOR UPDATE SKIP LOCKED" in src
    assert "push_back_at = CURRENT_TIMESTAMP" in src
    assert "except ImportError" in src
    assert "PostgreSQLConnection" in src


# ==================== py3.6 兼容守卫（getattr 降级，弹回#1 沿用） ====================

def _assert_py36_safe_source(src, label):
    tree = ast.parse(src, label)
    named_expr = getattr(ast, "NamedExpr", None)
    for node in ast.walk(tree):
        assert not isinstance(node, ast.JoinedStr), \
            label + ": f-string not allowed (py3.6)"
        if named_expr is not None:
            assert not isinstance(node, named_expr), \
                label + ": walrus not allowed (py3.6)"


def test_py36_safe_look_upon_source():
    _assert_py36_safe_source(_src(), "look_upon.py")
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "test_look_upon_db.py"),
              "r", encoding="utf-8") as f:
        _assert_py36_safe_source(f.read(), "test_look_upon_db.py")
