# -*- coding: utf-8 -*-
"""轻量型 LookUponX 行为验证（T0.5.3 / A5.2–A5.5）。

无 PG 凭据：sqlite3 内存库实现 DB-API 等价后端（SQL 方言翻译），
验证状态机与五项必须能力的行为；真机 FOR UPDATE SKIP LOCKED / JDBC
并发语义标记待验，不伪造连接成功。假 JDBC 用 java.sql 风格对象。
运行口径：python -m pytest vools/tests/test_look_upon_x_behavior.py
（py3.6 判据走清 env runner）
"""
import ast
import contextlib
import datetime
import os
import re
import sqlite3
import threading

import pytest

from vools.db import look_upon as lux


SCHEMA = """
CREATE TABLE {table} (
 task_id INTEGER PRIMARY KEY AUTOINCREMENT,
 value TEXT UNIQUE NOT NULL, state TEXT NOT NULL DEFAULT 'PENDING',
 worker_id TEXT, start_time TEXT, end_time TEXT,
 retry_count INT DEFAULT 0, max_retries INT DEFAULT 3, version INT DEFAULT 1,
 lock_time TEXT, payload TEXT, last_error TEXT, extra_desc TEXT,
 push_back_at TEXT, deps TEXT, deps_task_tables TEXT, cron_py_fun TEXT,
 priority INT DEFAULT 0)
"""


class SqliteBackend(object):
    """sqlite3 DB-API 后端：翻译 PG 方言，仅用于等价行为验证。"""

    def __init__(self, table="tasks"):
        self.table = table
        self.conn = sqlite3.connect(":memory:", check_same_thread=False)
        self.conn.execute(SCHEMA.format(table=table))
        self.conn.commit()
        self._lock = threading.RLock()
        self.sql_log = []

    def _normalize(self, sql, params):
        s = str(sql)
        value = None
        m = re.search(r"CURRENT_TIMESTAMP\s*-\s*INTERVAL '(\d+) minutes'", s)
        if m:
            ts = (datetime.datetime.utcnow()
                  - datetime.timedelta(minutes=int(m.group(1)))).strftime(
                      "%Y-%m-%d %H:%M:%S")
            s = s[:m.start()] + "'" + ts + "'" + s[m.end():]
        s = s.replace("::jsonb", "").replace("::text", "")
        s = s.replace("string_to_array(?, ',')::integer[]", "?")
        s = re.sub(r"\s+FOR UPDATE SKIP LOCKED\s*$", "", s)
        returning = " RETURNING value" in s
        if returning:
            s = s.replace(" RETURNING value", "")
        s = re.sub(r"\bON CONFLICT \(value\) DO NOTHING\b",
                   "ON CONFLICT (value) DO NOTHING", s)
        if "ON CONFLICT" in s and sqlite3.sqlite_version < "3.24.0":
            s = s.replace("INSERT INTO", "INSERT OR IGNORE INTO", 1)
            s = re.sub(r"\s*ON CONFLICT \(value\) DO NOTHING", "", s)
        if "RETURNING value" in str(sql) and params:
            value = params[0]
        return s, list(params or []), value

    def execute(self, sql, params=None):
        with self._lock:
            self.sql_log.append(("execute", str(sql)))
            s, args, value = self._normalize(sql, params)
            if "unnest(deps)" in str(sql):
                # sqlite 3.21 无 unnest：把候选 SQL 简化为「状态 + deps 列」，
                # 门控在 Python 侧按真源语义完成。
                states = re.search(r"state IN \(([^)]*)\)", s)
                s = "SELECT value, deps FROM %s WHERE state IN (%s) " \
                    "ORDER BY priority DESC, value" % (
                        self.table, states.group(1) if states else "'PENDING'")
            cur = self.conn.cursor()
            cur.execute(s, args)
            if "unnest(deps)" in str(sql):
                # sqlite 无 unnest：SQL 查出候选后在 Python 侧做同表 deps 门控
                rows = cur.fetchall()
                cols = [d[0] for d in cur.description]
                idx_v = cols.index("value")
                idx_d = cols.index("deps")
                out = []
                for row in rows:
                    deps = row[idx_d]
                    if not deps:
                        out.append((row[idx_v],))
                        continue
                    ids = [int(x) for x in str(deps).split(",") if str(x).strip()]
                    states = [self.conn.execute(
                        "SELECT state FROM %s WHERE task_id=?" % self.table,
                        (i,)).fetchone() for i in ids]
                    if all(st and st[0] == "COMPLETED" for st in states):
                        out.append((row[idx_v],))
                self.conn.commit()
                return out
            if s.lstrip().lower().startswith(("select", "with")):
                rows = cur.fetchall()
                if value is not None and cur.rowcount > 0:
                    return [(value,)]
                return [tuple(r) for r in rows]
            self.conn.commit()
            if value is not None and cur.rowcount > 0:
                return [(value,)]
            return []

    @contextlib.contextmanager
    def transaction(self):
        with self._lock:
            yield self

    def tx_exec(self, conn, sql, params):
        with self._lock:
            self.sql_log.append(("tx_exec", str(sql)))
            s, args, _ = self._normalize(sql, params)
            self.conn.execute(s, args)

    def tx_query(self, conn, sql, params=None):
        with self._lock:
            self.sql_log.append(("tx_query", str(sql)))
            s, args, _ = self._normalize(sql, params)
            cur = self.conn.execute(s, args)
            return [tuple(r) for r in cur.fetchall()]

    def close(self):
        self.conn.close()


@pytest.fixture
def backend():
    b = SqliteBackend()
    yield b
    b.close()


def _look(backend, task_fn=None, **kw):
    return lux.LookUponX(backend, backend.table, task_function=task_fn,
                         backend_factory=lambda: SqliteBackend(backend.table),
                         **kw)


# ==================== A5.2 publish → claim → execute → submit → verify ====================

def test_a5_2_full_chain_no_pyspark(backend):
    """sqlite 等价后端跑通全链；p0（真 3.6.8 无 pyspark）可直接运行。"""
    import sys
    assert "pyspark" not in sys.modules
    lu = _look(backend, lambda value: {"sql": "select 1", "value": value})

    # publish
    assert lu.add_task("t1", payload={"sql": "select 1"}, priority=5) is True
    assert lu.get_payload("t1") == {"sql": "select 1"}
    assert lu.status() == {"PENDING": 1}

    # claim（含 FOR UPDATE SKIP LOCKED 语义的等价路径）
    assert lu.acquire("wk1", lock_timeout_min=5) == "t1"
    assert lu.status() == {"LOCKED": 1}

    # execute
    assert lu.execute_task("t1", "wk1") is True
    assert lu.status() == {"COMPLETED": 1}

    # submit：只回传一次（result.json 幂等）
    pending = lu.settled_unpushed()
    assert len(pending) == 1 and pending[0][0] == "t1"
    lu.mark_push_back("t1")
    assert lu.settled_unpushed() == []
    assert any("FOR UPDATE SKIP LOCKED" in sql for _, sql in backend.sql_log)


def test_a5_2_retry_then_fail(backend):
    """失败按 max_retries 进入 RETRY_PENDING / FAILED，不丢任务。"""
    calls = []

    def flaky(value):
        calls.append(value)
        raise RuntimeError("boom")

    lu = _look(backend, flaky, max_retries=1)
    lu.add_task("bad")
    assert lu.acquire("wk1") == "bad"
    assert lu.execute_task("bad", "wk1") is False
    assert lu.status() == {"RETRY_PENDING": 1}
    assert lu.acquire("wk2") == "bad"
    assert lu.execute_task("bad", "wk2") is False
    assert lu.status() == {"FAILED": 1}
    assert len(calls) == 2


# ==================== A5.3 JdbcBackend（无 psycopg2 机器） ====================

class FakeJavaResult(object):
    def __init__(self, rows):
        self._rows = rows
        width = len(rows[0]) if rows else 0
        self._meta = type("Meta", (),
                          {"getColumnCount": lambda self, w=width: w})()

    def getMetaData(self):
        return self._meta

    def next(self):
        if not self._rows:
            return False
        self._current = self._rows.pop(0)
        return True

    def getString(self, i):
        return self._current[i - 1]


class FakeJavaStmt(object):
    def __init__(self, conn, sql):
        self.conn, self.sql = conn, sql
        self.bound = []

    def _bind(self, i, v):
        self.bound.append((i, v))

    def setNull(self, i, t):
        self._bind(i, None)

    def setBoolean(self, i, v):
        self._bind(i, v)

    def setInt(self, i, v):
        self._bind(i, v)

    def setDouble(self, i, v):
        self._bind(i, v)

    def setString(self, i, v):
        self._bind(i, v)

    def execute(self):
        up = self.sql.upper()
        self.conn.on_execute(self.sql, self.bound, "execute")   # 副作用
        # JDBC：SELECT（及本测试里的 RETURNING）才有 ResultSet；DML 返回 False
        return "SELECT" in up or "RETURNING" in up

    def executeUpdate(self):
        return self.conn.on_execute(self.sql, self.bound, "update")

    def executeQuery(self):
        rows = self.conn.on_execute(self.sql, self.bound, "query")
        return FakeJavaResult(rows)

    def getResultSet(self):
        rows = self.conn.on_execute(self.sql, self.bound, "result")
        return FakeJavaResult(rows)

    def close(self):
        pass


class FakeJavaConn(object):
    """java.sql.Connection 风格假对象：单任务状态机脚本。"""

    def __init__(self):
        self.state = "PENDING"
        self.events = []

    def setAutoCommit(self, flag):
        self.events.append(("autocommit", flag))

    def prepareStatement(self, sql):
        return FakeJavaStmt(self, sql)

    def on_execute(self, sql, bound, kind):
        self.events.append((kind, sql[:40], tuple(bound)))
        up = sql.upper()
        if "INSERT INTO" in up:
            self.state = "PENDING"
            return [("t1",)] if "RETURNING" in up else []
        if "SET STATE='LOCKED'" in up:
            self.state = "LOCKED"
            return 1
        if "SET STATE='RUNNING'" in up:
            self.state = "RUNNING"
            return 1
        if "STATE='COMPLETED'" in up:
            self.state = "COMPLETED"
            return 1
        if "SET PUSH_BACK_AT" in up:
            return 1
        if "SELECT VALUE FROM" in up and "COUNT(*)" not in up:
            return [("t1",)] if self.state in ("PENDING", "RETRY_PENDING") else []
        if "SELECT STATE, COUNT(*)" in up:
            return [(self.state, 1)]
        if "SELECT PAYLOAD" in up:
            return [("{}",)]
        if "SELECT VALUE, STATE" in up and "PUSH_BACK_AT" in up:
            return [("t1", self.state, "", "", "")] \
                if self.state == "COMPLETED" else []
        return [] if kind in ("execute", "update") else []

    def commit(self):
        self.events.append(("commit",))

    def rollback(self):
        self.events.append(("rollback",))

    def close(self):
        self.events.append(("close",))


def test_a5_3_jdbc_backend_same_use_case(monkeypatch):
    """无 psycopg2 时 JdbcBackend 跑同一 publish→claim→execute→submit 用例。"""
    monkeypatch.setattr(lux, "_psycopg2", None)
    conn = FakeJavaConn()
    b = lux.JdbcBackend(conn)
    lu = lux.LookUponX(b, "tasks", task_function=lambda value: "ok",
                       backend_factory=lambda: lux.JdbcBackend(FakeJavaConn()))
    assert lu.add_task("t1") is True
    assert lu.acquire("wk_jdbc") == "t1"
    assert conn.state == "LOCKED"
    assert lu.execute_task("t1", "wk_jdbc") is True
    assert conn.state == "COMPLETED"
    assert len(lu.settled_unpushed()) == 1
    lu.mark_push_back("t1")
    assert any(e[0] == "autocommit" for e in conn.events)


# ==================== A5.4 执行期续锁 / 超时回收 ====================

def test_a5_4_lease_renew_and_stale_reclaim(backend):
    """锁超时 5s、任务 12s：续锁 UPDATE 使任务不被误判死锁重跑。"""
    lu = _look(backend, lambda value: "done", renew_interval_s=5)
    lu.add_task("long")
    assert lu.acquire("wk1", lock_timeout_min=5) == "long"
    backend.conn.execute(
        "UPDATE tasks SET lock_time='2000-01-01 00:00:00' WHERE value='long'")
    backend.conn.commit()
    # 过期锁被回收（LOCKED -> PENDING），而不是判死锁重跑
    lu.clean_stale_locks(5)
    assert lu.status() == {"PENDING": 1}
    # 模拟执行期续锁线程：独立连接 UPDATE lock_time（不真睡 12 秒）
    recorded = []

    class Recorder(object):
        def execute(self, sql, params=None):
            recorded.append((sql, params))
            return []

        def close(self):
            pass

    lu._backend_factory = lambda: Recorder()
    stop = threading.Event()
    t = threading.Thread(target=lu._renew_loop,
                         args=("long", "wk1", stop, 0.01))
    t.start()
    stop.wait(0.06)
    stop.set()
    t.join(2)
    assert recorded and "lock_time=CURRENT_TIMESTAMP" in recorded[0][0]
    # 刚续过锁的行不会被 5 分钟超时规则回收
    lu.acquire("wk1", lock_timeout_min=5)
    lu.clean_stale_locks(5)
    assert lu.status() == {"LOCKED": 1}


# ==================== A5.5 多 worker 并发不重复 ====================

def test_a5_5_two_workers_no_duplicate(backend):
    """两 worker 同时抢一个任务：只有一人拿到，任务函数只执行一次。"""
    seen = []
    lock = threading.Lock()

    def task_fn(value):
        with lock:
            seen.append(value)
        return "ok"

    backend.added = None
    lu = _look(backend, task_fn)
    lu.add_task("only_one")
    barrier = threading.Barrier(2)
    results = []

    def worker(name):
        local = _look(backend, task_fn)
        barrier.wait()
        got = local.acquire(name, lock_timeout_min=5)
        results.append((name, got))
        if got:
            local.execute_task(got, name)

    threads = [threading.Thread(target=worker, args=("wk_a",)),
               threading.Thread(target=worker, args=("wk_b",))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)

    winners = [name for name, got in results if got == "only_one"]
    assert len(winners) == 1
    assert seen == ["only_one"]
    assert lu.status() == {"COMPLETED": 1}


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


def test_py36_safe_behavior_test_module():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "test_look_upon_x_behavior.py"),
              "r", encoding="utf-8") as f:
        _assert_py36_safe_source(f.read(), "test_look_upon_x_behavior.py")
