# -*- coding: utf-8 -*-
"""vools.db.look_upon — 轻量型 PG 任务表引擎（LookUponX + 双后端）。

真源（只读对照）：D:/work/Clip/Jump/common/look_upon_x.py。与 p3 表体系版
（vools.pyk.look_upon）并存、互不吞并：本模块 **不依赖 pyspark**，
只依赖 DB-API 连接层；psycopg2 为可选依赖，缺失时给明确安装提示。

必须保留的能力（计划 §W5）：执行期续锁、多 worker（FOR UPDATE SKIP LOCKED）、
clean_stale_locks 超时回收、result.json 幂等回传、PgBackend / JdbcBackend 双后端。

连接管理复用 vools.db.postgresql.PostgreSQLConnection；本模块不另写连接池。
旧入口 shim（Jump/common/look_upon_x.py → re-export）列在 W8 清单，真源本体不改。
"""
from __future__ import absolute_import

import contextlib
import datetime
import json
import logging
import os
import re
import threading
import time
import traceback

from .postgresql import PostgreSQLConnection

__all__ = ["LookUponX", "PgBackend", "JdbcBackend", "TaskFunctionError",
           "default_backend", "SCHEMA_SQL", "ALTER_SQL", "ACTIVE_STATES"]

log = logging.getLogger("vools.db.look_upon")

# psycopg2 可选导入：缺失不让 import vools.db 整体崩，只在建 PgBackend 时报错。
try:
    import psycopg2 as _psycopg2
except ImportError:                      # pragma: no cover - 无 psycopg2 的正常路径
    _psycopg2 = None

# 表名可配置（公开库不落生产库名/连接串）。
TASK_TABLE_P2 = os.environ.get("LUX_TASK_TABLE_P2", "vic_p2_tasks")
TASK_TABLE_P3 = os.environ.get("LUX_TASK_TABLE_P3", "vic_p3_tasks")
PG_DSN = os.environ.get("LUX_PG_DSN", "")
# 真源 look_upon_x.py 配置区的 PG_KWARGS：分字段连接参数（默认空）。
# default_backend 仅在其非空时优先使用（与真源一致），公开部署默认走 env/config。
PG_KWARGS = {}

ACTIVE_STATES = "('PENDING','LOCKED','RUNNING','RETRY_PENDING')"
_SAFE_TABLE = re.compile(r"^[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)?$")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS {table} (
    task_id      SERIAL PRIMARY KEY,
    value        VARCHAR(200) NOT NULL UNIQUE,
    state        VARCHAR(20)  NOT NULL
                 CHECK (state IN ('PENDING','LOCKED','RUNNING','COMPLETED','FAILED','RETRY_PENDING'))
                 DEFAULT 'PENDING',
    worker_id    VARCHAR(50),
    start_time   TIMESTAMP,
    end_time     TIMESTAMP,
    retry_count  INT DEFAULT 0,
    max_retries  INT DEFAULT 3,
    version      INT DEFAULT 1,
    lock_time    TIMESTAMP,
    payload      JSONB,
    last_error   TEXT,
    extra_desc   TEXT,
    push_back_at TIMESTAMP,
    deps         INTEGER[],
    deps_task_tables JSONB,
    cron_py_fun  TEXT,
    priority     INT DEFAULT 0
)
"""

ALTER_SQL = [
    "ALTER TABLE {table} ADD COLUMN IF NOT EXISTS deps INTEGER[]",
    "ALTER TABLE {table} ADD COLUMN IF NOT EXISTS deps_task_tables JSONB",
    "ALTER TABLE {table} ADD COLUMN IF NOT EXISTS cron_py_fun TEXT",
    "ALTER TABLE {table} ADD COLUMN IF NOT EXISTS priority INT DEFAULT 0",
]


def _parse_dsn(dsn):
    """'dbname=x user=u port=5432' -> dict（不依赖 psycopg2）。"""
    out = {}
    for item in str(dsn or "").split():
        if "=" in item:
            k, v = item.split("=", 1)
            out[k.strip()] = v.strip()
    return out


class PgBackend(object):
    """psycopg2 后端：连接管理复用 PostgreSQLConnection。

    dsn 或分字段 kw 均可。测试可注 connection_factory（与 PostgreSQLConnection
    同签名），无需真实 PG 凭据；此时不要求本机装 psycopg2。
    """

    def __init__(self, dsn=None, connection_factory=None, **kw):
        if connection_factory is None and _psycopg2 is None:
            raise RuntimeError(
                "PgBackend 需要 psycopg2，但本机未安装；请安装 vools[pg] "
                "（pip install 'vools[pg]'）或改用 JdbcBackend。")
        params = _parse_dsn(dsn)
        params.update(kw or {})
        factory = connection_factory or PostgreSQLConnection
        port = params.get("port")
        if port is not None:
            port = int(port)
        extra = dict(params)
        for key in ("host", "port", "user", "password", "dbname"):
            extra.pop(key, None)
        self._pconn = factory(
            host=params.get("host"), port=port, user=params.get("user"),
            password=params.get("password"), database=params.get("dbname"),
            **extra)

    def execute(self, sql, params=None):
        sql_pg = str(sql).replace("?", "%s")
        rows = self._pconn.query(sql_pg, list(params or [])) if self._is_select(sql) \
            else self._pconn.execute(sql_pg, list(params or []))
        return [tuple(r) for r in (rows or [])]

    @staticmethod
    def _is_select(sql):
        head = str(sql).strip().lstrip("(").lower()
        return head.startswith(("select", "show", "with"))

    @contextlib.contextmanager
    def transaction(self):
        # PostgreSQLConnection.transaction() 产出 cursor，出口统一 commit/rollback。
        with self._pconn.transaction() as cur:
            yield cur

    def tx_exec(self, conn, sql, params):
        conn.execute(str(sql).replace("?", "%s"), list(params or []))

    def tx_query(self, conn, sql, params=None):
        conn.execute(str(sql).replace("?", "%s"), list(params or []))
        rows = conn.fetchall() or []
        return [tuple(r) for r in rows]

    def close(self):
        try:
            self._pconn.close()
        except Exception:
            pass


class JdbcBackend(object):
    """java.sql.Connection 适配器（单连接，每个 worker 一个实例）。

    conn 可是 py4j 的 java.sql.Connection，也可是任何提供
    prepareStatement / commit / rollback / setAutoCommit 的对象。
    """

    def __init__(self, conn):
        self._conn = conn
        self._conn.setAutoCommit(False)

    @staticmethod
    def _bind(stmt, params):
        for i, p in enumerate(params or (), 1):
            if p is None:
                stmt.setNull(i, 12)
            elif isinstance(p, bool):
                stmt.setBoolean(i, p)
            elif isinstance(p, int):
                stmt.setInt(i, p)
            elif isinstance(p, float):
                stmt.setDouble(i, p)
            else:
                stmt.setString(i, str(p))

    @staticmethod
    def _result_rows(rs):
        meta = rs.getMetaData()
        n = meta.getColumnCount()
        rows = []
        while rs.next():
            rows.append(tuple(rs.getString(i + 1) for i in range(n)))
        return rows

    def execute(self, sql, params=None):
        stmt = self._conn.prepareStatement(sql)
        try:
            self._bind(stmt, params)
            if stmt.execute():
                return self._result_rows(stmt.getResultSet())
            self._conn.commit()
            return []
        except Exception:
            self._conn.rollback()
            raise
        finally:
            try:
                stmt.close()
            except Exception:
                pass

    @contextlib.contextmanager
    def transaction(self):
        yield self._conn
        try:
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise

    def tx_exec(self, conn, sql, params):
        stmt = conn.prepareStatement(sql)
        try:
            self._bind(stmt, params)
            stmt.executeUpdate()
        finally:
            try:
                stmt.close()
            except Exception:
                pass

    def tx_query(self, conn, sql, params=None):
        stmt = conn.prepareStatement(sql)
        try:
            if params:
                self._bind(stmt, params)
            return self._result_rows(stmt.executeQuery())
        finally:
            try:
                stmt.close()
            except Exception:
                pass

    def close(self):
        try:
            self._conn.close()
        except Exception:
            pass


def default_backend(connection_factory=None):
    """构造默认 PgBackend：PG_KWARGS/PG_DSN 配置区 > LUX_PG_DSN > PostgreSQLConnection env/config。

    不再依赖 Clip 侧 vault.py；连接参数由 PostgreSQLConnection 从 PG_* env /
    vools.config 读取。``PG_KWARGS`` 非空时优先（真源 look_upon_x.default_backend 口径）。
    """
    if PG_DSN or PG_KWARGS:
        return PgBackend(PG_DSN or None, connection_factory=connection_factory, **PG_KWARGS)
    return PgBackend(None, connection_factory=connection_factory)


class TaskFunctionError(Exception):
    pass


class LookUponX(object):
    """轻量型任务表引擎：PENDING→LOCKED→RUNNING→COMPLETED/FAILED/RETRY_PENDING。"""

    def __init__(self, backend, dbtable, task_function=None,
                 max_retries=1, retry_delay_min=5, renew_interval_s=120,
                 backend_factory=None):
        self.b = backend
        self.table = dbtable
        self.task_function = task_function
        self.max_retries = max_retries
        self.retry_delay_min = retry_delay_min
        self.renew_interval_s = renew_interval_s
        self._backend_factory = backend_factory or default_backend
        self._schema_ready = False

    # ---------------- 表管理 ----------------

    def _ensure_schema(self):
        if self._schema_ready:
            return
        for sql in ALTER_SQL:
            try:
                self.b.execute(sql.format(table=self.table))
            except Exception as e:
                log.warning("补列失败(忽略): %s", e)
        self._schema_ready = True

    def init_table(self, drop=False):
        if drop:
            self.b.execute("DROP TABLE IF EXISTS %s" % self.table)
        self.b.execute(SCHEMA_SQL.format(table=self.table))
        for sql in ALTER_SQL:
            try:
                self.b.execute(sql.format(table=self.table))
            except Exception as e:
                log.warning("补列失败(忽略): %s", e)
        self._schema_ready = True

    def add_tasks(self, values):
        n = 0
        for v in values:
            rows = self.b.execute(
                "INSERT INTO %s (value, max_retries) VALUES (?, ?) "
                "ON CONFLICT (value) DO NOTHING RETURNING value" % self.table,
                (v, self.max_retries))
            n += 1 if rows else 0
        return n

    def add_task(self, value, payload=None, extra_desc=None, max_retries=None,
                 deps=None, deps_task_tables=None, cron_py_fun=None, priority=0):
        """插入单个任务（含 payload / DAG deps / 门控代码）；返回是否真正插入。"""
        self._ensure_schema()
        mr = max_retries if max_retries is not None else self.max_retries
        deps_str = None
        if deps:
            deps_str = ",".join(str(int(d)) for d in deps)
        dtt = None
        if deps_task_tables:
            dtt = json.dumps(deps_task_tables, ensure_ascii=False)
        rows = self.b.execute(
            "INSERT INTO %s (value, payload, extra_desc, max_retries, deps, "
            "deps_task_tables, cron_py_fun, priority) "
            "VALUES (?, ?::jsonb, ?, ?, string_to_array(?, ',')::integer[], "
            "?::jsonb, ?, ?) "
            "ON CONFLICT (value) DO NOTHING RETURNING value" % self.table,
            (value, json.dumps(payload or {}, ensure_ascii=False, default=str),
             extra_desc, mr, deps_str, dtt, cron_py_fun, int(priority or 0)))
        return bool(rows)

    def status(self):
        rows = self.b.execute(
            "SELECT state, count(*) FROM %s GROUP BY state ORDER BY 1" % self.table)
        out = {}
        for r in rows:
            try:
                out[r[0]] = int(r[1])
            except (TypeError, ValueError):
                out[r[0]] = 0
        return out

    def get_payload(self, value):
        try:
            rows = self.b.execute(
                "SELECT payload::text FROM %s WHERE value = ?" % self.table,
                (value,))
            if rows and rows[0][0]:
                return json.loads(rows[0][0])
        except Exception as e:
            log.debug("读 payload 失败: %s", e)
        return {}

    def settled_unpushed(self):
        """已终态且 result.json 尚未回传（push_back_at IS NULL）。"""
        return self.b.execute(
            "SELECT value, state, coalesce(last_error,''), "
            "coalesce(extra_desc,''), end_time FROM %s "
            "WHERE state IN ('COMPLETED','FAILED') AND push_back_at IS NULL "
            "ORDER BY value" % self.table)

    def mark_push_back(self, value):
        """结果回传幂等标记：同一任务只传一次（真源语义）。"""
        self.b.execute(
            "UPDATE %s SET push_back_at = CURRENT_TIMESTAMP WHERE value = ?"
            % self.table, (value,))

    def tasks(self, states=None):
        where = " WHERE state IN (%s)" % states if states else ""
        return self.b.execute(
            "SELECT value, state, worker_id, retry_count, "
            "coalesce(last_error,'') FROM %s%s ORDER BY value" % (self.table, where))

    # ---------------- 状态机 ----------------

    def clean_stale_locks(self, timeout_min=10):
        sql = """
            UPDATE %s
            SET state = CASE
                    WHEN state = 'LOCKED'  THEN 'PENDING'
                    WHEN state = 'RUNNING' THEN 'RETRY_PENDING'
                END,
                retry_count = CASE WHEN state = 'RUNNING'
                                   THEN retry_count + 1 ELSE retry_count END,
                lock_time = NULL, version = version + 1
            WHERE lock_time < CURRENT_TIMESTAMP - INTERVAL '%d minutes'
              AND state IN ('LOCKED','RUNNING')""" % (self.table, int(timeout_min))
        return self.b.execute(sql)

    def acquire(self, worker_id, states=("PENDING", "RETRY_PENDING"),
                lock_timeout_min=60):
        """门控：同表 deps → 跨表 deps → cron_py_fun → 加事务锁（SKIP LOCKED）。"""
        self._ensure_schema()
        self.clean_stale_locks(lock_timeout_min)
        for value in self._candidates(states):
            try:
                if not self._cross_deps_satisfied(value):
                    continue
                code = self._cron_code(value)
                if code and not self._gate_ok(value, code, worker_id):
                    continue
            except Exception as e:
                log.warning("门控校验异常, 跳过 %s: %s", value, e)
                continue
            got = self._lock_value(worker_id, value, states)
            if got:
                return got
        return None

    def _candidates(self, states, limit=50):
        states_str = ",".join("'%s'" % s for s in states)
        sql = ("SELECT value FROM %s WHERE state IN (%s) "
               "AND (deps IS NULL OR NOT EXISTS ("
               "    SELECT 1 FROM unnest(deps) AS d(dep_id) "
               "    LEFT JOIN %s dep ON dep.task_id = d.dep_id "
               "    WHERE dep.task_id IS NULL OR dep.state <> 'COMPLETED')) "
               "ORDER BY coalesce(priority, 0) DESC, value LIMIT %d"
               % (self.table, states_str, self.table, int(limit)))
        return [r[0] for r in self.b.execute(sql)]

    def _lock_value(self, worker_id, value, states):
        """事务内 FOR UPDATE SKIP LOCKED：≥2 worker 不重复领取同一行。"""
        states_str = ",".join("'%s'" % s for s in states)
        with self.b.transaction() as conn:
            rows = self.b.tx_query(
                conn,
                "SELECT value FROM %s WHERE value = ? AND state IN (%s) "
                "FOR UPDATE SKIP LOCKED" % (self.table, states_str),
                (value,))
            if not rows:
                return None
            self.b.tx_exec(conn,
                           "UPDATE %s SET state='LOCKED', "
                           "lock_time=CURRENT_TIMESTAMP, worker_id=?, "
                           "version=version+1 WHERE value=?" % self.table,
                           (worker_id, value))
            return value

    def _cron_code(self, value):
        try:
            rows = self.b.execute(
                "SELECT coalesce(cron_py_fun, '') FROM %s WHERE value = ?"
                % self.table, (value,))
        except Exception as e:
            log.debug("读 cron_py_fun 失败: %s", e)
            return ""
        return (rows[0][0] or "") if rows else ""

    _GATE_RESERVED = frozenset(("value", "table", "query", "count",
                                "state_of", "done"))

    def _gate_ok(self, value, code, worker_id=None):
        ns = {
            "value": value, "table": self.table, "worker_id": worker_id,
            "query": self.b.execute, "count": self._count,
            "state_of": self._state_of, "done": self._done,
        }
        try:
            exec(compile(code, "<cron:%s>" % value, "exec"), ns, ns)
        except Exception as e:
            log.warning("cron_py_fun 执行异常(视为未就绪) %s: %s", value, e)
            return False
        fn = ns.get("check")
        if not callable(fn):
            fn = None
            for k, v in ns.items():
                if k.startswith("__") or k in self._GATE_RESERVED:
                    continue
                if callable(v) and getattr(v, "__module__", None) is None:
                    fn = v
        if fn is None:
            log.warning("cron_py_fun 未定义 check(): %s", value)
            return False
        try:
            return bool(fn())
        except Exception as e:
            log.warning("cron_py_fun 判定异常(视为未就绪) %s: %s", value, e)
            return False

    def _count(self, sql, params=None):
        rows = self.b.execute(sql, params)
        return int(rows[0][0]) if rows else 0

    def _state_of(self, value, table=None):
        t = table or self.table
        if not _SAFE_TABLE.match(str(t)):
            log.error("非法表名: %r", t)
            return None
        try:
            rows = self.b.execute(
                "SELECT state FROM %s WHERE value = ?" % t, (value,))
        except Exception as e:
            log.debug("读状态失败 %s/%s: %s", t, value, e)
            return None
        return rows[0][0] if rows else None

    def _done(self, value, table=None):
        return self._state_of(value, table) == "COMPLETED"

    def _cross_deps_satisfied(self, value):
        try:
            rows = self.b.execute(
                "SELECT deps_task_tables::text FROM %s WHERE value = ?"
                % self.table, (value,))
        except Exception as e:
            log.debug("读 deps_task_tables 失败: %s", e)
            return True
        raw = rows[0][0] if rows else None
        if not raw:
            return True
        try:
            mapping = json.loads(raw) if isinstance(raw, str) else raw
        except Exception:
            log.warning("deps_task_tables 解析失败 %s: %r", value, raw)
            return True
        if not mapping or not isinstance(mapping, dict):
            return True
        for other_table, dep_ids in mapping.items():
            if not _SAFE_TABLE.match(str(other_table)):
                log.error("deps_task_tables 非法表名: %r", other_table)
                return False
            if isinstance(dep_ids, str):
                dep_ids = [dep_ids]
            if not isinstance(dep_ids, list) or not dep_ids:
                continue
            if "all" in [str(x).lower() for x in dep_ids]:
                if self._count("SELECT count(*) FROM %s WHERE state <> 'COMPLETED'"
                               % other_table) > 0:
                    return False
                continue
            ids = []
            for x in dep_ids:
                s = str(x).strip()
                if not s.isdigit():
                    log.error("deps_task_tables 非法 task_id: %r", x)
                    return False
                ids.append(s)
            n = self._count(
                "SELECT count(*) FROM %s WHERE task_id IN (%s) "
                "AND state = 'COMPLETED'" % (other_table, ",".join(ids)))
            if n < len(ids):
                return False
        return True

    def _renew_loop(self, value, worker_id, stop_evt, every_s):
        """执行期续锁：独立连接（self.b 单连接非线程安全）。"""
        b = None
        try:
            b = self._backend_factory()
        except Exception as e:
            log.debug("续锁线程无法建独立连接, 跳过续锁: %s", e)
            return
        try:
            while not stop_evt.wait(every_s):
                try:
                    b.execute(
                        "UPDATE %s SET lock_time=CURRENT_TIMESTAMP, "
                        "version=version+1 WHERE value=? AND worker_id=? "
                        "AND state='RUNNING'" % self.table, (value, worker_id))
                except Exception as e:
                    log.debug("续锁失败 %s: %s", value, e)
        finally:
            try:
                b.close()
            except Exception:
                pass

    def execute_task(self, value, worker_id):
        """RUNNING → 执行 → COMPLETED / RETRY_PENDING / FAILED。"""
        self.b.execute(
            "UPDATE %s SET state='RUNNING', start_time=CURRENT_TIMESTAMP, "
            "worker_id=?, version=version+1 WHERE value=?" % self.table,
            (worker_id, value))
        stop_evt = threading.Event()
        threading.Thread(
            target=self._renew_loop,
            args=(value, worker_id, stop_evt, max(30, int(self.renew_interval_s))),
            name="renew-%s" % value, daemon=True).start()
        try:
            if self.task_function is None:
                raise TaskFunctionError("task_function 未提供")
            result = self.task_function(value)
        except Exception as e:
            msg = str(e)
            if not isinstance(e, TaskFunctionError):
                msg = "任务 %s 执行失败: %s" % (value, msg)
            self.b.execute("""
                UPDATE %s SET
                    state = case when max_retries > retry_count
                                 then 'RETRY_PENDING' else 'FAILED' end,
                    retry_count = retry_count + 1,
                    end_time = CURRENT_TIMESTAMP,
                    last_error = ?, version = version + 1
                WHERE value = ? AND worker_id = ?""" % self.table,
                (msg, value, worker_id))
            log.warning("任务失败: %s -> %s", value, msg[:200])
            return False
        finally:
            stop_evt.set()
        if isinstance(result, dict):
            last_error = json.dumps(result, ensure_ascii=False, default=str)
        elif result is None:
            last_error = None
        else:
            last_error = str(result)
        self.b.execute("""
            UPDATE %s SET state='COMPLETED', end_time=CURRENT_TIMESTAMP,
                   last_error=?, version=version+1
            WHERE value=? AND worker_id=?""" % self.table,
            (last_error, value, worker_id))
        log.info("任务完成: %s", value)
        return True

    def run_forever(self, worker_id, interval=10, lock_timeout_min=60,
                    max_rounds=None):
        """常驻轮询；max_rounds 仅供测试收敛（None = 真正常驻）。"""
        log.info("worker=%s 常驻启动 (table=%s, interval=%ss)",
                 worker_id, self.table, interval)
        idle, rounds = 0, 0
        while max_rounds is None or rounds < max_rounds:
            rounds += 1
            try:
                value = self.acquire(worker_id,
                                     lock_timeout_min=lock_timeout_min)
                if value is None:
                    idle += 1
                    time.sleep(interval)
                    continue
                idle = 0
                self.execute_task(value, worker_id)
            except KeyboardInterrupt:
                log.info("Ctrl+C 退出")
                return
            except Exception as e:
                log.error("轮询异常(继续): %s: %s\n%s",
                          type(e).__name__, e, traceback.format_exc()[-400:])
                time.sleep(interval)
