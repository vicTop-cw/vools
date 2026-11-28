# -*- coding: utf-8 -*-
"""
vools.sql.oracle.connection - Oracle 数据库连接实现

提供 Oracle 数据库连接的具体实现，基于 python-oracledb（优先）或 cx_Oracle，
封装连接管理、SQL 执行、事务控制等功能。

连接串（dsn）优先使用显式 dsn 参数；否则由
``host:port/service_name`` 拼成 EZConnect 形式（service_name 为空时退化为
``host:port``）。
"""

from typing import Any, Optional, Sequence

from ..core.connection import Connection
from ..core.result import ResultSet

DEFAULT_PORT = 1521


def _import_driver():
    """
    探测可用的 Oracle 驱动

    返回：
        (driver_module, driver_name) 二元组

    异常：
        ImportError: oracledb 与 cx_Oracle 均不可用
    """
    try:
        import oracledb
        return oracledb, 'oracledb'
    except ImportError:
        pass

    try:
        import cx_Oracle
        return cx_Oracle, 'cx_Oracle'
    except ImportError:
        raise ImportError(
            'No Oracle driver available. Please install oracledb or cx_Oracle.')


def is_driver_available() -> bool:
    """
    检查 Oracle 驱动是否可导入

    返回：
        True 表示 oracledb 或 cx_Oracle 至少一个可用
    """
    try:
        _import_driver()
        return True
    except ImportError:
        return False


class OracleConnection(Connection):
    """
    Oracle 数据库连接实现类

    提供统一的连接管理、SQL 执行、事务控制接口。

    用法：
        conn = OracleConnection(host='127.0.0.1', port=1521,
                                user='system', password='***',
                                service_name='FREEPDB1')
        conn.connect()
        result = conn.execute('SELECT 1 FROM dual')
        conn.close()

    上下文管理器用法：
        with OracleConnection(user='system', password='***',
                              service_name='FREEPDB1') as conn:
            conn.execute('SELECT 1 FROM dual')
    """

    def __init__(self, host: str = 'localhost', port: int = DEFAULT_PORT,
                 user: str = 'system', password: str = '',
                 service_name: str = '', dsn: Optional[str] = None,
                 **kwargs):
        """
        初始化 Oracle 连接

        参数：
            host: 主机名或 IP，默认 'localhost'
            port: 监听端口，默认 1521，必须为 1..65535
            user: 用户名，默认 'system'
            password: 密码
            service_name: 服务名（如 FREEPDB1），与 host/port 一起拼 dsn
            dsn: 显式连接串，优先级高于 host/port/service_name
            **kwargs: 额外连接参数，将透传给驱动 connect()

        异常：
            ValueError: host/user 为空或非字符串、port 越界、dsn 为空串
            TypeError: port 非整数、password/service_name 类型不符
        """
        if not isinstance(host, str) or not host.strip():
            raise ValueError(
                'OracleConnection 的 host 必须是非空字符串，收到 %r' % (host,))

        if isinstance(port, bool) or not isinstance(port, int):
            raise TypeError(
                'OracleConnection 的 port 必须是整数，收到 %s: %r'
                % (type(port).__name__, port))

        if not (1 <= port <= 65535):
            raise ValueError(
                'OracleConnection 的 port 必须在 1..65535 之间，收到 %r' % (port,))

        if not isinstance(user, str) or not user.strip():
            raise ValueError(
                'OracleConnection 的 user 必须是非空字符串，收到 %r' % (user,))

        if password is not None and not isinstance(password, str):
            raise TypeError(
                'OracleConnection 的 password 必须是字符串，收到 %s'
                % type(password).__name__)

        if not isinstance(service_name, str):
            raise TypeError(
                'OracleConnection 的 service_name 必须是字符串，收到 %s'
                % type(service_name).__name__)

        if dsn is not None:
            if not isinstance(dsn, str) or not dsn.strip():
                raise ValueError(
                    'OracleConnection 的 dsn 必须是非空字符串，收到 %r' % (dsn,))

        self._host = host
        self._port = port
        self._user = user
        self._password = password or ''
        self._service_name = service_name.strip()
        self._dsn = dsn.strip() if isinstance(dsn, str) and dsn.strip() else None
        self._conn_kwargs = kwargs
        self._conn = None
        self._connected = False
        # 契约：未连接成功时 _driver_name 为 None（认证/网络失败不残留驱动名）
        self._driver_name = None

    # ---------------- 属性 ----------------

    @property
    def host(self) -> str:
        return self._host

    @property
    def port(self) -> int:
        return self._port

    @property
    def user(self) -> str:
        return self._user

    @property
    def service_name(self) -> str:
        return self._service_name

    @property
    def driver_name(self) -> Optional[str]:
        """
        当前实际生效的驱动名（'oracledb' / 'cx_Oracle'）

        仅在连接建立成功后置位；未连接或连接失败时为 None。
        """
        return self._driver_name

    def get_dsn(self) -> str:
        """
        计算本次连接使用的 dsn

        返回：
            显式 dsn，或 ``host:port/service_name``，service_name 为空时为 ``host:port``
        """
        if self._dsn:
            return self._dsn
        if self._service_name:
            return '%s:%d/%s' % (self._host, self._port, self._service_name)
        return '%s:%d' % (self._host, self._port)

    # ---------------- 连接生命周期 ----------------

    def connect(self, **kwargs: Any) -> None:
        """
        建立 Oracle 数据库连接

        如果已有连接，先关闭再重新连接。
        驱动按 oracledb -> cx_Oracle 顺序探测，成功后记录实际驱动名。

        参数：
            **kwargs: 额外连接参数，会覆盖初始化时的参数
                      （支持传入 dsn / user / password 覆盖）

        异常：
            ImportError: 两个驱动都不可用
        """
        if self._connected:
            self.close()

        driver, driver_name = _import_driver()

        connect_kwargs = dict(self._conn_kwargs)
        connect_kwargs.update(kwargs)

        dsn = connect_kwargs.pop('dsn', None) or self.get_dsn()
        user = connect_kwargs.pop('user', self._user)
        password = connect_kwargs.pop('password', self._password)

        self._conn = driver.connect(user=user, password=password, dsn=dsn,
                                    **connect_kwargs)
        self._connected = True
        self._driver_name = driver_name

    def close(self) -> None:
        """
        关闭 Oracle 数据库连接

        关闭后 _connected 置 False、_driver_name 置 None。
        若连接已关闭，则不执行任何操作。
        """
        if not self._connected:
            return

        try:
            if self._conn is not None:
                self._conn.close()
        finally:
            self._conn = None
            self._connected = False
            self._driver_name = None

    # ---------------- SQL 执行 ----------------

    def execute(self, sql: str, params: Optional[Sequence] = None) -> ResultSet:
        """
        执行 SQL 查询

        对于 SELECT 查询（cursor.description 非 None），返回包含所有行的 ResultSet；
        对于 DML 语句，返回设置了 rowcount 的 ResultSet。

        参数：
            sql: 要执行的 SQL 语句
            params: SQL 参数，支持序列（与 :1,:2 位置绑定）或字典（:name 命名绑定）

        返回：
            ResultSet 查询结果集对象

        异常：
            RuntimeError: 连接未建立
        """
        if not self._connected or self._conn is None:
            raise RuntimeError('Database connection is not established')

        cursor = self._conn.cursor()
        try:
            if params is None:
                cursor.execute(sql)
            else:
                cursor.execute(sql, params)

            # 用 DB-API 权威信号（description）判断有无结果集
            if cursor.description is not None:
                columns = [desc[0] for desc in cursor.description]
                rows = cursor.fetchall()
                return ResultSet(
                    columns=columns,
                    rows=rows,
                    rowcount=len(rows),
                )

            return ResultSet(
                columns=[],
                rows=[],
                rowcount=cursor.rowcount,
            )
        finally:
            cursor.close()

    def executemany(self, sql: str, seq_of_params: Sequence[Sequence]) -> int:
        """
        批量执行 SQL 语句

        参数：
            sql: 要执行的 SQL 语句
            seq_of_params: 参数序列的序列

        返回：
            受影响的总行数

        异常：
            RuntimeError: 连接未建立
        """
        if not self._connected or self._conn is None:
            raise RuntimeError('Database connection is not established')

        cursor = self._conn.cursor()
        try:
            cursor.executemany(sql, seq_of_params)
            rowcount = cursor.rowcount
        finally:
            cursor.close()

        return rowcount if rowcount >= 0 else len(seq_of_params)

    def commit(self) -> None:
        """
        提交事务

        连接未建立时不执行任何操作。
        """
        if self._connected and self._conn is not None:
            self._conn.commit()

    def rollback(self) -> None:
        """
        回滚事务

        连接未建立时不执行任何操作。
        """
        if self._connected and self._conn is not None:
            self._conn.rollback()

    def cursor(self) -> object:
        """
        获取底层驱动游标对象

        返回：
            驱动原生 cursor

        异常：
            RuntimeError: 连接未建立
        """
        if not self._connected or self._conn is None:
            raise RuntimeError('Database connection is not established')
        return self._conn.cursor()

    def __repr__(self) -> str:
        status = 'connected' if self._connected else 'closed'
        return 'OracleConnection(dsn=%r, user=%r, driver=%r, status=%s)' % (
            self.get_dsn(), self._user, self._driver_name, status)


__all__ = [
    'OracleConnection',
    'is_driver_available',
    'DEFAULT_PORT',
]
