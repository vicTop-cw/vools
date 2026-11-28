# -*- coding: utf-8 -*-
"""
vools.sql.oracle - Oracle 方言包

提供 Oracle 数据库方言的完整实现，包括方言类、连接类以及便捷的连接函数。
驱动基于 python-oracledb（优先）或 cx_Oracle 二选一，缺失时不抛异常，
由 is_available() 返回 False。

用法：
    from vools.sql.oracle import connect, OracleDialect, OracleConnection

    # 便捷方式
    conn = connect(user='system', password='***', service_name='FREEPDB1')
    result = conn.execute('SELECT 1 FROM dual')

    # 手动方式
    dialect = OracleDialect()
    conn = dialect.create_connection(
        host='127.0.0.1', port=1521,
        user='system', password='***', service_name='FREEPDB1')
    conn.connect()
"""

from .dialect import OracleDialect
from .connection import OracleConnection, is_driver_available, DEFAULT_PORT

_dialect = None


def _get_dialect() -> OracleDialect:
    """
    获取（惰性创建）Oracle 方言单例
    """
    global _dialect
    if _dialect is None:
        _dialect = OracleDialect()
    return _dialect


def is_available() -> bool:
    """
    检查 Oracle 驱动是否可用（oracledb 或 cx_Oracle）
    """
    return _get_dialect().is_available()


def connect(host: str = 'localhost', port: int = DEFAULT_PORT,
            user: str = 'system', password: str = '',
            service_name: str = '', dsn: str = None, **kwargs) -> OracleConnection:
    """
    创建并连接 Oracle 数据库

    参数：
        host: 主机名或 IP
        port: 监听端口，默认 1521
        user: 用户名
        password: 密码
        service_name: 服务名（如 FREEPDB1 / XEPDB1）
        dsn: 显式连接串，优先级最高
        **kwargs: 额外连接参数

    返回：
        已连接的 OracleConnection 实例
    """
    conn = OracleConnection(host=host, port=port, user=user,
                           password=password, service_name=service_name,
                           dsn=dsn, **kwargs)
    conn.connect()
    return conn


__all__ = [
    'OracleDialect', 'OracleConnection', 'connect',
    'is_available', 'is_driver_available', 'DEFAULT_PORT',
]
