# -*- coding: utf-8 -*-
"""tests/sql/test_oracle_dialect.py — Oracle 方言层单元测试（无需真库/真驱动）

覆盖 OracleDialect 对 Dialect 抽象契约的实现：
  * config / paramstyle / 引号风格（双引号标识符、单引号字符串）
  * Oracle 类型映射（NUMBER / VARCHAR2 / CLOB / DATE / TIMESTAMP / BLOB）
  * create_connection / get_builder_class / is_available
  * 无驱动时 is_available() 返回 False 且不抛异常

驱动存在性用 sys.modules 打桩控制，测试结论不依赖本机是否真的装了
oracledb / cx_Oracle（真库连库校验见 realtime_dialect_check.py）。
"""
import datetime
import decimal
import sys
import types

import pytest

import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

from vools.sql.core.builder import BaseSqlBuilder
from vools.sql.core.dialect import Dialect
from vools.sql.core.types import SqlTypeMapper
from vools.sql.oracle import DEFAULT_PORT, OracleDialect, OracleConnection
from vools.sql.oracle.dialect import OracleDialect as OracleDialectDirect

_DRIVERS = ('oracledb', 'cx_Oracle')


@pytest.fixture
def dialect():
    return OracleDialect()


@pytest.fixture
def no_driver(monkeypatch):
    """屏蔽两个 Oracle 驱动，模拟"干净环境未装驱动"。"""
    for name in _DRIVERS:
        monkeypatch.setitem(sys.modules, name, None)
    return None


def _fake_driver_module(name):
    mod = types.ModuleType(name)
    mod.connect = lambda **kwargs: None
    return mod


# --------------------------------------------------------------------------
# 抽象契约
# --------------------------------------------------------------------------

class TestAbstractContract:
    def test_not_abstract(self):
        """必须实现完 Dialect 的全部抽象方法，才能被实例化。"""
        assert OracleDialect.__abstractmethods__ == frozenset()

    def test_is_dialect_subclass(self, dialect):
        assert isinstance(dialect, Dialect)

    def test_package_export_is_same_class(self):
        assert OracleDialect is OracleDialectDirect


# --------------------------------------------------------------------------
# 配置与占位符风格
# --------------------------------------------------------------------------

class TestConfig:
    def test_config_identity(self, dialect):
        cfg = dialect.get_config()
        assert cfg.name == 'oracle'
        assert cfg.driver == 'oracledb'

    def test_config_defaults(self, dialect):
        cfg = dialect.get_config()
        assert cfg.default_port == DEFAULT_PORT == 1521
        assert cfg.default_host == 'localhost'
        assert cfg.default_user == 'system'

    def test_config_quotes(self, dialect):
        cfg = dialect.get_config()
        assert cfg.identifier_quote == '"'
        assert cfg.string_quote == "'"

    def test_get_paramstyle(self, dialect):
        """python-oracledb / cx_Oracle 支持 named 绑定（:name）。"""
        assert dialect.get_paramstyle() == 'named'
        assert dialect.get_config().paramstyle == 'named'


# --------------------------------------------------------------------------
# 标识符 / 字符串引用
# --------------------------------------------------------------------------

class TestQuoting:
    def test_quote_identifier(self, dialect):
        assert dialect.quote_identifier('users') == '"users"'

    def test_quote_identifier_preserves_case(self, dialect):
        """双引号包裹后大小写敏感，不能擅自 upper()。"""
        assert dialect.quote_identifier('MixedCase') == '"MixedCase"'

    def test_quote_identifier_escapes_double_quote(self, dialect):
        assert dialect.quote_identifier('ta"ble') == '"ta""ble"'

    def test_quote_identifier_empty(self, dialect):
        assert dialect.quote_identifier('') == '""'

    def test_quote_identifier_rejects_non_str(self, dialect):
        with pytest.raises(TypeError):
            dialect.quote_identifier(123)

    def test_quote_string(self, dialect):
        assert dialect.quote_string('hello') == "'hello'"

    def test_quote_string_escapes_single_quote(self, dialect):
        assert dialect.quote_string("it's") == "'it''s'"

    def test_quote_string_empty(self, dialect):
        assert dialect.quote_string('') == "''"

    def test_quote_string_rejects_non_str(self, dialect):
        with pytest.raises(TypeError):
            dialect.quote_string(None)


# --------------------------------------------------------------------------
# 类型映射（Oracle 特有）
# --------------------------------------------------------------------------

class TestTypeMapping:
    def test_type_mapper_instance(self, dialect):
        mapper = dialect.get_type_mapper()
        assert isinstance(mapper, SqlTypeMapper)

    def test_type_mapper_not_shared(self):
        """每个方言实例用自己的 mapper，避免污染全局映射。"""
        a = OracleDialect().get_type_mapper()
        b = OracleDialect().get_type_mapper()
        assert a is not b

    @pytest.mark.parametrize('py_type, sql_type', [
        (int, 'NUMBER'),
        (decimal.Decimal, 'NUMBER'),
        (float, 'BINARY_DOUBLE'),
        (bool, 'NUMBER(1)'),
        (str, 'VARCHAR2'),
        (bytes, 'BLOB'),
        (datetime.date, 'DATE'),
        (datetime.datetime, 'TIMESTAMP'),
    ])
    def test_get_sql_type(self, dialect, py_type, sql_type):
        assert dialect.get_type_mapper().get_sql_type(py_type) == sql_type

    @pytest.mark.parametrize('sql_type, py_type', [
        ('NUMBER', decimal.Decimal),
        ('NUMERIC', decimal.Decimal),
        ('INTEGER', int),
        ('BINARY_DOUBLE', float),
        ('VARCHAR2', str),
        ('NVARCHAR2', str),
        ('CLOB', str),
        ('NCLOB', str),
        ('BLOB', bytes),
        ('RAW', bytes),
        ('DATE', datetime.datetime),
        ('TIMESTAMP', datetime.datetime),
        ('TIMESTAMP WITH TIME ZONE', datetime.datetime),
    ])
    def test_get_py_type(self, dialect, sql_type, py_type):
        assert dialect.get_type_mapper().get_py_type(sql_type) == py_type

    def test_get_py_type_case_insensitive(self, dialect):
        assert dialect.get_type_mapper().get_py_type('varchar2') == str

    def test_number_maps_to_decimal_not_float(self, dialect):
        """Oracle NUMBER 是精确数值，映射成 float 会引入误差。"""
        assert dialect.get_type_mapper().get_py_type('NUMBER') is decimal.Decimal

    def test_date_maps_to_datetime_not_date(self, dialect):
        """Oracle DATE 自带时分秒，映射成 datetime.date 会丢时间。"""
        assert dialect.get_type_mapper().get_py_type('DATE') is datetime.datetime


# --------------------------------------------------------------------------
# 构建器 / 连接工厂
# --------------------------------------------------------------------------

class TestBuilderAndConnection:
    def test_get_builder_class(self, dialect):
        assert dialect.get_builder_class() == BaseSqlBuilder

    def test_builder_uses_named_placeholder(self, dialect):
        builder = dialect.get_builder_class()()
        builder._paramstyle = dialect.get_paramstyle()
        sql, params = builder.select('*').from_('users').where('id = :id', 1).build()
        assert 'SELECT * FROM users' in sql

    def test_create_connection_returns_unconnected_oracle_connection(self, dialect):
        conn = dialect.create_connection(
            host='127.0.0.1', port=1521, user='system',
            password='pwd', service_name='FREEPDB1')
        assert isinstance(conn, OracleConnection)
        assert conn.driver_name is None

    def test_create_connection_default_dsn(self, dialect):
        conn = dialect.create_connection(user='system', password='pwd',
                                         service_name='FREEPDB1')
        assert conn.get_dsn() == 'localhost:1521/FREEPDB1'


# --------------------------------------------------------------------------
# 驱动可用性（打桩，不依赖本机环境）
# --------------------------------------------------------------------------

class TestAvailability:
    def test_is_available_returns_bool(self, dialect):
        assert isinstance(dialect.is_available(), bool)

    def test_false_when_no_driver(self, dialect, no_driver):
        """无驱动时必须安静地返回 False，而不是抛 ImportError。"""
        assert dialect.is_available() is False

    def test_true_when_oracledb_present(self, dialect, monkeypatch):
        for name in _DRIVERS:
            monkeypatch.setitem(sys.modules, name, None)
        monkeypatch.setitem(sys.modules, 'oracledb',
                            _fake_driver_module('oracledb'))
        assert dialect.is_available() is True

    def test_true_when_only_cx_oracle_present(self, dialect, monkeypatch):
        for name in _DRIVERS:
            monkeypatch.setitem(sys.modules, name, None)
        monkeypatch.setitem(sys.modules, 'cx_Oracle',
                            _fake_driver_module('cx_Oracle'))
        assert dialect.is_available() is True
