# -*- coding: utf-8 -*-
"""tests/sql/test_oracle_connection.py — Oracle 连接层测试（Fake 驱动打桩，无需真库）

沿用 tests/test_sql_postgres_connection.py 的范式：用 sys.modules 注入假驱动
+ Fake 连接/游标，覆盖 OracleConnection 的参数校验、dsn 计算、连接生命周期、
SQL 执行与事务控制。真库校验见 vools/tests/sql/realtime_dialect_check.py。

打桩理由：本机是否装了 oracledb / cx_Oracle、Oracle 实例是否可连，都不应
影响连接层逻辑的回归结论。
"""
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

from vools.sql.core.result import ResultSet
from vools.sql.oracle.connection import (
    DEFAULT_PORT,
    OracleConnection,
    is_driver_available,
)

_DRIVERS = ('oracledb', 'cx_Oracle')


# --------------------------------------------------------------------------
# Fake 驱动 / 连接 / 游标
# --------------------------------------------------------------------------

class FakeCursor(object):
    def __init__(self, description=None, rows=None, rowcount=0):
        self.description = description
        self._rows = list(rows) if rows else []
        self.rowcount = rowcount
        self.closed = False
        self.execute_calls = []
        self.executemany_calls = []

    def execute(self, sql, params=None):
        self.execute_calls.append((sql, params))

    def executemany(self, sql, seq_of_params):
        self.executemany_calls.append((sql, list(seq_of_params)))

    def fetchall(self):
        return list(self._rows)

    def close(self):
        self.closed = True


class FakeDriverConnection(object):
    def __init__(self, cursor):
        self._cursor = cursor
        self.closed = False
        self.commit_calls = 0
        self.rollback_calls = 0

    def cursor(self):
        return self._cursor

    def close(self):
        self.closed = True

    def commit(self):
        self.commit_calls += 1

    def rollback(self):
        self.rollback_calls += 1


class FakeDriver(object):
    """假驱动模块：记录 connect() 的入参，返回预置的连接对象。"""

    def __init__(self, conn):
        self.conn = conn
        self.connect_calls = []

    def connect(self, **kwargs):
        self.connect_calls.append(kwargs)
        return self.conn


def _install_driver(monkeypatch, driver_name='oracledb', cursor=None):
    """把假驱动装进 sys.modules，返回 (driver, fake_conn)。"""
    cursor = cursor if cursor is not None else FakeCursor()
    fake_conn = FakeDriverConnection(cursor)
    driver = FakeDriver(fake_conn)

    for name in _DRIVERS:
        monkeypatch.setitem(sys.modules, name, None)
    mod = types.ModuleType(driver_name)
    mod.connect = driver.connect
    monkeypatch.setitem(sys.modules, driver_name, mod)
    return driver, fake_conn, cursor


def _connected(monkeypatch, cursor=None):
    """返回一个已连接（打桩）的 OracleConnection，供执行类用例复用。"""
    driver, fake_conn, cur = _install_driver(monkeypatch, cursor=cursor)
    conn = OracleConnection(host='127.0.0.1', port=1521, user='system',
                            password='pwd', service_name='FREEPDB1')
    conn.connect()
    return conn, driver, fake_conn, cur


# --------------------------------------------------------------------------
# 参数校验
# --------------------------------------------------------------------------

class TestInit:
    def test_defaults(self):
        conn = OracleConnection()
        assert conn.host == 'localhost'
        assert conn.port == DEFAULT_PORT == 1521
        assert conn.user == 'system'
        assert conn.service_name == ''
        assert conn.driver_name is None

    @pytest.mark.parametrize('host', ['', '   ', None, 123])
    def test_invalid_host(self, host):
        with pytest.raises(ValueError):
            OracleConnection(host=host)

    @pytest.mark.parametrize('port', ['1521', None, 1521.0, True])
    def test_port_not_int(self, port):
        with pytest.raises(TypeError):
            OracleConnection(port=port)

    @pytest.mark.parametrize('port', [0, -1, 65536])
    def test_port_out_of_range(self, port):
        with pytest.raises(ValueError):
            OracleConnection(port=port)

    @pytest.mark.parametrize('user', ['', '  ', None])
    def test_invalid_user(self, user):
        with pytest.raises(ValueError):
            OracleConnection(user=user)

    @pytest.mark.parametrize('password', [123, ['x']])
    def test_password_not_str(self, password):
        with pytest.raises(TypeError):
            OracleConnection(password=password)

    def test_password_none_treated_as_empty(self):
        assert OracleConnection(password=None)._password == ''

    @pytest.mark.parametrize('service_name', [123, ['FREEPDB1']])
    def test_service_name_not_str(self, service_name):
        with pytest.raises(TypeError):
            OracleConnection(service_name=service_name)

    @pytest.mark.parametrize('dsn', ['', '   '])
    def test_empty_dsn(self, dsn):
        with pytest.raises(ValueError):
            OracleConnection(dsn=dsn)


# --------------------------------------------------------------------------
# dsn 计算
# --------------------------------------------------------------------------

class TestDSN:
    def test_explicit_dsn_wins(self):
        conn = OracleConnection(host='10.0.0.1', port=1522, user='u',
                                service_name='SVC', dsn='myhost:1521/MYDB')
        assert conn.get_dsn() == 'myhost:1521/MYDB'

    def test_dsn_from_parts(self):
        conn = OracleConnection(host='127.0.0.1', port=1521, user='u',
                                service_name='FREEPDB1')
        assert conn.get_dsn() == '127.0.0.1:1521/FREEPDB1'

    def test_dsn_without_service_name(self):
        conn = OracleConnection(host='db.local', port=1522, user='u')
        assert conn.get_dsn() == 'db.local:1522'

    def test_service_name_is_stripped(self):
        conn = OracleConnection(host='h', user='u', service_name='  FREEPDB1  ')
        assert conn.service_name == 'FREEPDB1'
        assert conn.get_dsn() == 'h:1521/FREEPDB1'


# --------------------------------------------------------------------------
# 连接生命周期
# --------------------------------------------------------------------------

class TestConnect:
    def test_connect_uses_oracledb(self, monkeypatch):
        driver, fake_conn, _ = _install_driver(monkeypatch, 'oracledb')
        conn = OracleConnection(host='127.0.0.1', port=1521, user='system',
                                password='pwd', service_name='FREEPDB1')
        conn.connect()
        assert conn.driver_name == 'oracledb'
        assert driver.connect_calls == [{
            'user': 'system',
            'password': 'pwd',
            'dsn': '127.0.0.1:1521/FREEPDB1',
        }]

    def test_oracledb_preferred_over_cx_oracle(self, monkeypatch):
        _install_driver(monkeypatch, 'oracledb')
        # 两个驱动同时可用
        monkeypatch.setitem(sys.modules, 'cx_Oracle',
                            types.ModuleType('cx_Oracle'))
        conn = OracleConnection(user='system', password='pwd')
        conn.connect()
        assert conn.driver_name == 'oracledb'

    def test_falls_back_to_cx_oracle(self, monkeypatch):
        _install_driver(monkeypatch, 'cx_Oracle')
        conn = OracleConnection(user='system', password='pwd')
        conn.connect()
        assert conn.driver_name == 'cx_Oracle'

    def test_connect_without_driver_raises(self, monkeypatch):
        for name in _DRIVERS:
            monkeypatch.setitem(sys.modules, name, None)
        conn = OracleConnection(user='system', password='pwd')
        with pytest.raises(ImportError):
            conn.connect()
        assert conn.driver_name is None

    def test_connect_kwargs_override(self, monkeypatch):
        driver, _, _ = _install_driver(monkeypatch)
        conn = OracleConnection(host='127.0.0.1', user='system', password='pwd')
        conn.connect(user='scott', password='tiger', dsn='h:1521/S')
        assert driver.connect_calls[0]['user'] == 'scott'
        assert driver.connect_calls[0]['password'] == 'tiger'
        assert driver.connect_calls[0]['dsn'] == 'h:1521/S'

    def test_extra_kwargs_passthrough(self, monkeypatch):
        driver, _, _ = _install_driver(monkeypatch)
        conn = OracleConnection(user='system', password='pwd', sid='FREE')
        conn.connect()
        assert driver.connect_calls[0]['sid'] == 'FREE'

    def test_reconnect_closes_previous(self, monkeypatch):
        driver, fake_conn, _ = _install_driver(monkeypatch)
        conn = OracleConnection(user='system', password='pwd')
        conn.connect()
        first = fake_conn
        conn.connect()
        assert first.closed is True
        assert len(driver.connect_calls) == 2

    def test_close_resets_state(self, monkeypatch):
        _, fake_conn, _ = _install_driver(monkeypatch)
        conn = OracleConnection(user='system', password='pwd')
        conn.connect()
        conn.close()
        assert fake_conn.closed is True
        assert conn.driver_name is None

    def test_close_without_connect_is_noop(self):
        conn = OracleConnection()
        conn.close()  # 不抛异常
        assert conn.driver_name is None

    def test_context_manager_closes(self, monkeypatch):
        _, fake_conn, _ = _install_driver(monkeypatch)
        conn = OracleConnection(user='system', password='pwd')
        with conn:
            assert conn.driver_name == 'oracledb'
        assert fake_conn.closed is True

    def test_repr(self, monkeypatch):
        _install_driver(monkeypatch)
        conn = OracleConnection(host='h', user='system', password='pwd',
                                service_name='S')
        text = repr(conn)
        assert 'OracleConnection(' in text
        assert "'h:1521/S'" in text
        assert "'system'" in text
        assert 'closed' in text
        conn.connect()
        assert 'connected' in repr(conn)


# --------------------------------------------------------------------------
# SQL 执行
# --------------------------------------------------------------------------

class TestExecute:
    def test_execute_before_connect_raises(self):
        with pytest.raises(RuntimeError):
            OracleConnection().execute('select 1 from dual')

    def test_executemany_before_connect_raises(self):
        with pytest.raises(RuntimeError):
            OracleConnection().executemany('insert into t values (:1)', [(1,)])

    def test_cursor_before_connect_raises(self):
        with pytest.raises(RuntimeError):
            OracleConnection().cursor()

    def test_select_returns_resultset(self, monkeypatch):
        cur = FakeCursor(description=[('A',), ('B',)], rows=[(1, 'x'), (2, 'y')])
        conn, _, _, cur = _connected(monkeypatch, cursor=cur)
        result = conn.execute('select a, b from t')
        assert isinstance(result, ResultSet)
        assert result.columns == ['A', 'B']
        assert result.rowcount == 2
        assert len(result.fetchall()) == 2
        assert cur.closed is True

    def test_dml_returns_rowcount(self, monkeypatch):
        cur = FakeCursor(description=None, rowcount=3)
        conn, _, _, cur = _connected(monkeypatch, cursor=cur)
        result = conn.execute('update t set a = 1')
        assert result.columns == []
        assert result.rowcount == 3
        assert cur.closed is True

    @pytest.mark.parametrize('params', [(1, 'x'), {'a': 1, 'b': 'x'}])
    def test_params_forwarded(self, monkeypatch, params):
        conn, _, _, cur = _connected(monkeypatch)
        conn.execute('insert into t values (:1, :2)', params)
        assert cur.execute_calls == [('insert into t values (:1, :2)', params)]

    def test_executemany_returns_rowcount(self, monkeypatch):
        cur = FakeCursor(rowcount=3)
        conn, _, _, cur = _connected(monkeypatch, cursor=cur)
        rows = [(1, 'x'), (2, 'y'), (1, 'z')]
        assert conn.executemany('insert into t values (:1, :2)', rows) == 3
        assert cur.executemany_calls == [('insert into t values (:1, :2)', rows)]
        assert cur.closed is True

    def test_executemany_falls_back_to_len(self, monkeypatch):
        """驱动不回报 rowcount（-1）时回退用参数行数，避免返回负数。"""
        cur = FakeCursor(rowcount=-1)
        conn, _, _, _ = _connected(monkeypatch, cursor=cur)
        rows = [(1,), (2,)]
        assert conn.executemany('insert into t values (:1)', rows) == 2

    def test_commit_and_rollback(self, monkeypatch):
        conn, _, fake_conn, _ = _connected(monkeypatch)
        conn.commit()
        conn.rollback()
        assert fake_conn.commit_calls == 1
        assert fake_conn.rollback_calls == 1

    def test_commit_rollback_without_connect_is_noop(self):
        conn = OracleConnection()
        conn.commit()
        conn.rollback()  # 不抛异常

    def test_cursor_returns_driver_cursor(self, monkeypatch):
        cur = FakeCursor()
        conn, _, _, _ = _connected(monkeypatch, cursor=cur)
        assert conn.cursor() is cur


# --------------------------------------------------------------------------
# 驱动探测辅助函数
# --------------------------------------------------------------------------

class TestDriverProbe:
    def test_available_true(self, monkeypatch):
        _install_driver(monkeypatch)
        assert is_driver_available() is True

    def test_available_false(self, monkeypatch):
        for name in _DRIVERS:
            monkeypatch.setitem(sys.modules, name, None)
        assert is_driver_available() is False


# --------------------------------------------------------------------------
# 真库校验（无实例时自动跳过，不伪造通过）
# --------------------------------------------------------------------------

@pytest.mark.integration
def test_realtime_oracle_select_from_dual(monkeypatch):
    """真库可用时校验 SELECT 1 FROM dual；无驱动/无实例则跳过。"""
    if not is_driver_available():
        pytest.skip('no Oracle driver installed (oracledb / cx_Oracle)')

    conn = OracleConnection(
        host=os.environ.get('ORA_HOST', '127.0.0.1'),
        port=int(os.environ.get('ORA_PORT', DEFAULT_PORT)),
        user=os.environ.get('ORA_USER', 'system'),
        password=os.environ.get('ORA_PASSWORD', 'Oracle#2026'),
        service_name=os.environ.get('ORA_SERVICE', 'FREEPDB1'),
    )
    try:
        conn.connect()
    except Exception as exc:  # 实例不在线时跳过，而不是让基线变红
        pytest.skip('Oracle instance not reachable: %s' % exc)

    result = conn.execute('SELECT 1 AS ONE FROM dual')
    assert result.rowcount == 1
    assert result.columns == ['ONE']
    conn.close()
