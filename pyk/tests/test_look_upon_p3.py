# -*- coding: utf-8 -*-
"""T0.5.4 p3 表体系版 look_upon 回灌 pyk 单测（A5.1 / A5.6）。

判据覆盖：
- A5.6 dbtable 任务表跑通 add_tasks -> run_until_done -> reset_tasks：
  用 sqlite3 内存库作为 DB-API 状态后端 + 假 LookUpon（不连 PG），
  真机 PG 连接不在本机验证范围内（无凭据，不伪造连接成功）。
- 回灌能力：jsonb_encode / jsonb_decode 往返、cli_execute（假 subprocess，
  不拉起外部进程）、DAG deps 校验（缺失依赖 / 环）、run_until_done 连接回收
  （回灌真源 try/finally close）。

运行口径：cd pyk && python -m pytest tests/test_look_upon_p3.py
（py3.6 判据命令走清 env runner，见 fist-mbt/.fist-mbt/tmp/py36_check_runner.py）
"""
import ast
import json as _json
import os
import sqlite3

import pytest

from vools.pyk import look_upon as lu

_FAKE_SCHEMA = ["task_name", "value", "state", "deps", "worker_id"]


class FakeDF(object):
    """假 DataFrame：仅提供 _is_lookupon_table 与 worker 计数所需接口。"""

    def __init__(self, columns=None, count=0):
        self.columns = list(columns) if columns is not None else list(_FAKE_SCHEMA)
        self._count = count
        self._grouped = False

    def groupBy(self, *args, **kwargs):
        self._grouped = True
        return self

    def count(self):
        if self._grouped:
            # 模拟 groupBy(...).count().count()：首轮返回可再计数的 DF
            return FakeDF(columns=self.columns, count=0)
        return self._count


class FakeDB(object):
    """sqlite3 内存库：真实执行 INSERT/UPDATE/SELECT，不伪造连接成功。"""

    def __init__(self):
        self.conn = sqlite3.connect(":memory:")
        for table in ("lookupon", "other_table"):
            self.conn.execute(
                "CREATE TABLE %s (task_name TEXT PRIMARY KEY, value TEXT, "
                "state TEXT, deps TEXT, worker_id TEXT)" % table)
        self.conn.commit()

    def names(self, table="lookupon"):
        rows = self.conn.execute(
            "SELECT task_name FROM %s ORDER BY task_name" % table).fetchall()
        return [r[0] for r in rows]

    def states(self, table="lookupon"):
        rows = self.conn.execute(
            "SELECT task_name, state, worker_id FROM %s "
            "ORDER BY task_name" % table).fetchall()
        return rows

    def close(self):
        self.conn.close()


class FakeLookUpon(object):
    """LookUpon 的 DB-API 假实现：只替代 JDBC 连接层，保留模块级编排逻辑。"""

    DB = None
    instances = []

    def __init__(self, task_function, dbtable, init=False, tasks=None,
                 max_retries=3):
        self.task_function = task_function
        self.dbtable = dbtable.split(".")[-1]
        self.max_retries = max_retries
        self.closed = False
        FakeLookUpon.instances.append(self)
        if init and tasks:
            self.add_tasks(tasks)

    def add_tasks(self, tasks, deps=None, **kwargs):
        deps = deps or {}
        for t in tasks:
            name = t if isinstance(t, str) else t["task_name"]
            value = name if isinstance(t, str) else t.get("value", name)
            dep = deps.get(name)
            FakeDB_CONN.execute(
                "INSERT OR REPLACE INTO %s VALUES (?, ?, ?, ?, ?)"
                % self.dbtable,
                (name, value, "PENDING",
                 _json.dumps(dep) if dep else None, None))
        FakeDB_CONN.commit()

    def query(self, sql=""):
        return self._schema_df(sql)

    @classmethod
    def _schema_df(cls, sql):
        # 从 SQL 尾部的表名查 sqlite schema（真实元数据，不硬编码列清单）
        table = str(sql).strip().rstrip(";").split()[-1].split(".")[-1]
        try:
            rows = FakeDB_CONN.execute("PRAGMA table_info(%s)" % table).fetchall()
            columns = [r[1] for r in rows]
            count = FakeDB_CONN.execute(
                "SELECT COUNT(*) FROM %s" % table).fetchone()[0]
        except Exception:
            columns, count = [], 0
        return FakeDF(columns=columns, count=count)

    @classmethod
    def query(cls, sql):
        return cls._schema_df(sql)

    def run_until_done(self, worker_id, timeout_min=5, interval=10,
                       states=None):
        rows = FakeDB_CONN.execute(
            "SELECT task_name FROM %s WHERE state='PENDING'" % self.dbtable
        ).fetchall()
        for row in rows:
            name = row[0]
            FakeDB_CONN.execute(
                "UPDATE %s SET state='RUNNING', worker_id=? "
                "WHERE task_name=?" % self.dbtable, (worker_id, name))
            if self.task_function is not None:
                self.task_function(name)
            FakeDB_CONN.execute(
                "UPDATE %s SET state='COMPLETED' WHERE task_name=?"
                % self.dbtable, (name,))
        FakeDB_CONN.commit()

    def execute_sql(self, sql, params=None):
        FakeDB_CONN.execute(str(sql).replace("truncate table", "DELETE FROM")
                            .replace("public.", ""))
        FakeDB_CONN.commit()
        return []

    def reset_tasks(self, tasks):
        FakeDB_CONN.execute("DELETE FROM %s" % self.dbtable)
        FakeDB_CONN.commit()
        self.add_tasks(tasks)

    def close(self):
        self.closed = True


FakeDB_CONN = None


@pytest.fixture
def fake_dbtable(monkeypatch):
    """把模块级 LookUpon 换成 sqlite 后端的假实现。"""
    global FakeDB_CONN
    db = FakeDB()
    FakeDB_CONN = db.conn
    FakeLookUpon.instances = []
    monkeypatch.setattr(lu, "LookUpon", FakeLookUpon)
    yield db
    FakeDB_CONN = None
    db.close()


# ==================== A5.6 dbtable 任务表链路 ====================

def test_a5_6_add_run_reset_chain(fake_dbtable):
    """A5.6：add_tasks -> run_until_done -> reset_tasks 在 dbtable 上跑通。"""
    assert lu.add_tasks("lookupon", ["t1", "t2"]) is True
    assert fake_dbtable.names() == ["t1", "t2"]

    seen = []

    def task_fn(name):
        seen.append(name)

    lu.run_until_done(task_fn, "lookupon", worker_id="wk1")
    assert sorted(seen) == ["t1", "t2"]
    states = fake_dbtable.states()
    assert [row[1] for row in states] == ["COMPLETED", "COMPLETED"]
    assert [row[2] for row in states] == ["wk1", "wk1"]
    # 回灌真源修复：run_until_done 无论成功与否都 close 连接
    assert FakeLookUpon.instances[-1].closed is True

    lu.reset_tasks(["t3"])
    assert fake_dbtable.names() == ["t3"]
    assert fake_dbtable.states()[0][1] == "PENDING"


def test_a5_6_close_even_if_runner_raises(fake_dbtable, monkeypatch):
    """执行期异常路径也回收连接（真源回灌点，回归保护）。"""
    def boom(self, worker_id, timeout_min=5, interval=10, states=None):
        raise RuntimeError("fake runner failure")

    monkeypatch.setattr(FakeLookUpon, "run_until_done", boom)
    with pytest.raises(RuntimeError):
        lu.run_until_done(lambda name: None, "lookupon", worker_id="wk2")
    assert FakeLookUpon.instances[-1].closed is True


def test_a5_6_wrong_table_rejected(fake_dbtable):
    """非任务表（schema 不一致）被 _is_lookupon_table 拒绝。"""
    with pytest.raises(ValueError):
        lu.run_until_done(lambda name: None, "no_such_table",
                          worker_id="wk3")


# ==================== 回灌能力：jsonb / cli / DAG deps ====================

def test_jsonb_encode_decode_roundtrip():
    """payload 压缩编码往返：中文 / 数字 / 列表 / None 均还原为字符串语义。"""
    payload = {"sql": "select 1", "ds": "20261101", "n": 3,
               "tags": ["a", "b"], "empty": None}
    encoded = lu.jsonb_encode(payload)
    assert isinstance(encoded, str)
    assert "select 1" not in encoded           # value 已压缩，不落明文
    decoded = lu.jsonb_decode(encoded)
    assert decoded == {"sql": "select 1", "ds": "20261101", "n": "3",
                       "tags": '["a", "b"]', "empty": ""}
    # list 包装（psycopg2 JSONB / JDBC 多形态）兼容
    # 注意：decode 输入须是 encode 产出的 Z:/R: 压缩串；对已解码的明文
    # 再 decode 不在协议约定内（unZipB64 会按前缀误判），故不作该断言。
    assert lu.jsonb_decode([encoded]) == decoded
    assert lu.jsonb_decode("not-json") == {}
    assert lu.jsonb_encode(None) == "{}"


def test_cli_execute_with_fake_subprocess(monkeypatch):
    """cli_execute 命令拼装与结果归一化（假 subprocess，不拉外部进程）。"""
    calls = []

    class FakeProc(object):
        returncode = 0
        stdout = "ok\n"
        stderr = ""

    def fake_run(argv, **kwargs):
        calls.append((argv, kwargs))
        return FakeProc()

    monkeypatch.setattr(lu.subprocess, "run", fake_run)
    result = lu.cli_execute({
        "cli": {"cmd": "python script.py", "args": ["--x", "1"],
                "stdin_from_value": False}
    })
    assert result["ok"] is True
    assert result["stdout"] == "ok\n"
    assert result["error"] is None
    assert calls[0][0] == ["python", "script.py", "--x", "1"]
    # 无命令且无法推断语言 -> 明确错误，不静默跳过
    bad = lu.cli_execute({"task_type": ""})
    assert bad["ok"] is False
    assert "无法推断命令" in bad["error"]


def test_dag_deps_validation_missing_and_cycle():
    """DAG deps：依赖存在性 + 环检测（绕过 JDBC __init__，走纯校验路径）。"""
    lu_obj = object.__new__(lu.LookUpon)
    lu_obj.dbtable = "public.lookupon"
    rows_ok = [[[1, "t1", "[2]"], [2, "t2", "[]"]]]
    rows_missing = [[[1, "t1", "[99]"]]]
    rows_cycle = [[[1, "t1", "[2]"], [2, "t2", "[1]"]]]

    def make_fake(rows):
        def fake_execute_sql(sql, params=None, commit=True):
            return rows
        return fake_execute_sql

    lu_obj._execute_sql = make_fake(rows_ok)
    lu_obj._validate_deps_dag()                       # 无异常
    lu_obj._execute_sql = make_fake(rows_missing)
    with pytest.raises(lu.DagValidationError):
        lu_obj._validate_deps_dag()
    lu_obj._execute_sql = make_fake(rows_cycle)
    with pytest.raises(lu.DagValidationError):
        lu_obj._validate_deps_dag()


# ==================== py3.6 兼容守卫（getattr 降级，弹回#1 沿用） ====================

def test_py36_safe_test_module():
    """本测试文件 py3.6 干净；look_upon.py 是冻结遗留态（含历史 f-string），
    本轮只回灌无 f-string 的 try/finally 片段，不对整文件做语法守卫。"""
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "test_look_upon_p3.py"),
              "r", encoding="utf-8") as f:
        src = f.read()
    tree = ast.parse(src, "test_look_upon_p3.py")
    named_expr = getattr(ast, "NamedExpr", None)
    for node in ast.walk(tree):
        assert not isinstance(node, ast.JoinedStr), \
            "test_look_upon_p3.py: f-string not allowed (py3.6)"
        if named_expr is not None:
            assert not isinstance(node, named_expr), \
                "test_look_upon_p3.py: walrus not allowed (py3.6)"
