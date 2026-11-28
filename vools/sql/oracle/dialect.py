# -*- coding: utf-8 -*-
"""
vools.sql.oracle.dialect - Oracle 方言实现

提供 Oracle 数据库方言的具体实现，包括类型映射、连接创建、
标识符引用、参数占位符风格等功能。

驱动侧优先探测 python-oracledb，其次 cx_Oracle；两者都未安装时
``is_available()`` 返回 False（不抛异常），由调用方决定是否降级。
"""

import datetime
import decimal
from typing import Optional

from ..core.dialect import Dialect
from ..core.config import DialectConfig
from ..core.types import SqlTypeMapper
from ..core.builder import BaseSqlBuilder
from .connection import OracleConnection


class OracleDialect(Dialect):
    """
    Oracle 方言实现类

    提供 Oracle 特有的类型映射（NUMBER / VARCHAR2 / CLOB / DATE 等）、
    双引号标识符引用、named 参数占位符风格。

    用法：
        dialect = OracleDialect()
        conn = dialect.create_connection(
            host='127.0.0.1', port=1521,
            user='system', password='***', service_name='FREEPDB1')
        conn.connect()
    """

    _config: Optional[DialectConfig] = None
    _type_mapper: Optional[SqlTypeMapper] = None

    def __init__(self):
        """
        初始化 Oracle 方言
        """
        self._init_config()
        self._init_type_mapper()

    def _init_config(self) -> None:
        """
        初始化方言配置

        Oracle 默认监听 1521；占位符风格为 named（``:param_0``），
        标识符用双引号，字符串用单引号。
        """
        self._config = DialectConfig(
            name='oracle',
            driver='oracledb',
            default_port=1521,
            default_host='localhost',
            default_user='system',
            default_database='',
            paramstyle='named',
            identifier_quote='"',
            string_quote="'",
        )

    def _init_type_mapper(self) -> None:
        """
        初始化 Oracle 类型映射器

        Python -> Oracle：
            int / decimal.Decimal -> NUMBER
            float                 -> BINARY_DOUBLE
            bool                  -> NUMBER(1)
            str                   -> VARCHAR2
            bytes                 -> BLOB
            date                  -> DATE
            datetime              -> TIMESTAMP

        Oracle -> Python：
            NUMBER -> decimal.Decimal（Oracle NUMBER 为精确数值，避免浮点误差；
                                      需要整数的场景用 INTEGER 或显式取整）
            VARCHAR2 / NVARCHAR2 / CHAR / CLOB -> str
            BLOB / RAW -> bytes
            DATE / TIMESTAMP -> datetime.datetime（Oracle DATE 自带时分秒，
                                 不能映射成 datetime.date，否则丢时间部分）
        """
        mapper = SqlTypeMapper()  # 用实例，避免污染全局映射

        mapper.register_type(int, 'NUMBER')
        mapper.register_type(float, 'BINARY_DOUBLE')
        mapper.register_type(bool, 'NUMBER(1)')
        mapper.register_type(str, 'VARCHAR2')
        mapper.register_type(bytes, 'BLOB')
        mapper.register_type(datetime.date, 'DATE')
        mapper.register_type(datetime.datetime, 'TIMESTAMP')
        mapper.register_type(decimal.Decimal, 'NUMBER')

        sql_to_py = mapper._sql_to_py
        sql_to_py['NUMBER'] = decimal.Decimal
        sql_to_py['NUMERIC'] = decimal.Decimal
        sql_to_py['DECIMAL'] = decimal.Decimal
        sql_to_py['INTEGER'] = int
        sql_to_py['INT'] = int
        sql_to_py['FLOAT'] = float
        sql_to_py['BINARY_DOUBLE'] = float
        sql_to_py['BINARY_FLOAT'] = float
        sql_to_py['VARCHAR2'] = str
        sql_to_py['NVARCHAR2'] = str
        sql_to_py['CHAR'] = str
        sql_to_py['NCHAR'] = str
        sql_to_py['CLOB'] = str
        sql_to_py['NCLOB'] = str
        sql_to_py['LONG'] = str
        sql_to_py['BLOB'] = bytes
        sql_to_py['RAW'] = bytes
        sql_to_py['DATE'] = datetime.datetime
        sql_to_py['TIMESTAMP'] = datetime.datetime
        sql_to_py['TIMESTAMP WITH TIME ZONE'] = datetime.datetime
        sql_to_py['TIMESTAMP WITH LOCAL TIME ZONE'] = datetime.datetime

        self._type_mapper = mapper

    def get_config(self) -> DialectConfig:
        """
        获取 Oracle 方言配置

        返回：
            DialectConfig 实例
        """
        return self._config

    def get_type_mapper(self) -> SqlTypeMapper:
        """
        获取 Oracle 类型映射器

        返回：
            SqlTypeMapper 实例
        """
        return self._type_mapper

    def create_connection(self, **kwargs) -> 'OracleConnection':
        """
        创建 Oracle 数据库连接

        参数：
            **kwargs: 连接参数，如 host / port / user / password / service_name / dsn

        返回：
            OracleConnection 实例（尚未 connect）
        """
        return OracleConnection(**kwargs)

    def quote_identifier(self, identifier: str) -> str:
        """
        用双引号引用标识符（表名、列名等）

        Oracle 使用双引号引用标识符，内部的双引号需转义为两个双引号。
        注意：被双引号包裹后大小写敏感，未加引号时 Oracle 会折叠为大写。

        参数：
            identifier: 标识符名称

        返回：
            引用后的标识符
        """
        if not isinstance(identifier, str):
            raise TypeError(
                'quote_identifier 需要字符串，收到 %s' % type(identifier).__name__)
        escaped = identifier.replace('"', '""')
        return '"%s"' % escaped

    def quote_string(self, value: str) -> str:
        """
        用单引号引用字符串值

        Oracle 使用单引号引用字符串，内部的单引号需转义为两个单引号。

        参数：
            value: 字符串值

        返回：
            引用后的字符串
        """
        if not isinstance(value, str):
            raise TypeError(
                'quote_string 需要字符串，收到 %s' % type(value).__name__)
        escaped = value.replace("'", "''")
        return "'%s'" % escaped

    def get_builder_class(self) -> type:
        """
        获取 SQL 构建器类

        Oracle 直接使用基础构建器 BaseSqlBuilder（占位符由 paramstyle 决定）。

        返回：
            SQL 构建器类
        """
        return BaseSqlBuilder

    def get_paramstyle(self) -> str:
        """
        获取参数占位符风格

        Oracle（python-oracledb / cx_Oracle）使用 named 风格（``:name``）。

        返回：
            'named'
        """
        return 'named'

    def is_available(self) -> bool:
        """
        检查 Oracle 驱动是否可用

        依次探测 python-oracledb 与 cx_Oracle，任一可导入即为 True。
        两者都缺失时返回 False，不抛异常。

        返回：
            True 表示至少有一个驱动可导入
        """
        try:
            import oracledb  # noqa: F401
            return True
        except ImportError:
            pass

        try:
            import cx_Oracle  # noqa: F401
            return True
        except ImportError:
            return False


__all__ = [
    'OracleDialect'
]
