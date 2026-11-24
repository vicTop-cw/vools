# T0.5.3 轻量型 p0 行为验证记录（A5.2–A5.5）

日期：2026-11-24　执行者：executor-1　环境：真 3.6.8（E:/Python36，无 pyspark、无 psycopg2）+ aider-venv 3.12.13。

## 验证口径（不伪造）

- A5.2 / A5.4 / A5.5：sqlite3 内存库实现 DB-API 等价后端（`SqliteBackend`，SQL 方言翻译），
  跑真实 `LookUponX` 状态机代码；可注入独立后端工厂验证续锁线程。
- A5.3：`JdbcBackend(FakeJavaConn)`（java.sql.Connection 风格假对象），monkeypatch 使 psycopg2
  不可用，验证「无 psycopg2 机器」同一 publish→claim→execute→submit 用例。
- **无 PG 凭据**：未连真机 PostgreSQL；真机 `FOR UPDATE SKIP LOCKED` 并发、JDBC JVM 连接、
  事务隔离与 `CURRENT_TIMESTAMP` 真实时钟语义标记 **真机待验**。
- A5.4 的「任务 sleep 12s」以 fake 时钟/短间隔续锁线程模拟（不真睡 12 秒），
  真机长任务续锁待部署环境复验。

## 实测结果（逐字计数）

| 判据 | 真 3.6.8（清 env runner） | aider-venv 3.12.13 | 说明 |
|---|---|---|---|
| `vools/tests/test_look_upon_x_behavior.py` | `...... [100%]` 6 passed | `...... [100%]` 6 passed | A5.2 全链 + 重试/失败 + A5.3 JDBC + A5.4 续锁/回收 + A5.5 双 worker + AST 守卫 |
| `vools/tests` 全量 | 见批次回执 | 见批次回执 | 0 fail |

## 关键断言

1. **A5.2**：`add_task(payload={"sql":...}) → acquire(wk1) → execute_task(wk1) → settled_unpushed() → mark_push_back()`：
   状态依次 PENDING→LOCKED→COMPLETED；payload 往返一致；结果只回传一次（第二次 `settled_unpushed() == []`）。
2. **A5.2 重试**：失败任务按 max_retries=1 进 RETRY_PENDING，再失败进 FAILED，任务函数执行恰好 2 次。
3. **A5.3**：psycopg2 置 None 后 JdbcBackend 全链通过；SQL 轨迹含 autocommit/prepare/commit。
4. **A5.4**：过期锁（lock_time=2000-01-01, timeout=5）被 `clean_stale_locks(5)` 回收为 PENDING，
   不判死锁重跑；续锁线程用独立连接发 `UPDATE ... lock_time=CURRENT_TIMESTAMP`，刚续锁的行不被回收。
5. **A5.5**：两 worker 用 Barrier 同步抢同一任务，仅 1 人获得，任务函数只执行 1 次，终态 COMPLETED。
6. py3.6 AST 守卫（getattr 降级）通过；测试期间 `sys.modules` 无 pyspark。

## 待验清单（真机）

- PG 侧 `FOR UPDATE SKIP LOCKED` 真实并发隔离与 ≥2 worker 跨进程抢占。
- JDBC JVM 连接（py4j / jaydebeapi）与 `setAutoCommit(False)` 真实事务。
- 执行期 12s 长任务的续锁线程在真实 5s 超时规则下不被误回收。
