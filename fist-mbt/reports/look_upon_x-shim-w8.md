# A5.7 旧入口 shim 待办清单（W8 执行，T0.5.2 只记录不改真源）

计划 §W5 改造点 4：`Jump/common/look_upon_x.py` → re-export 三名，
原有调用点不改仍可用。本批纪律：**不改 Clip 真源本体**（真源只读），
shim 落地列入 W8，此处仅给待办契约。

目标 shim 内容（W8 落）：

```python
# Jump/common/look_upon_x.py（W8 替换为以下 re-export）
from vools.db.look_upon import LookUponX, PgBackend, JdbcBackend  # noqa: F401
```

兼容性验收要点（W8）：
1. 原有 `from look_upon_x import LookUponX, PgBackend` 调用点不改可 import。
2. `LookUponX(PgBackend(...), "vic_tasks_indicators", task_function=fn)` 构造成功。
3. 旧 CLI（`python look_upon_x.py init|add|status|run`）若仍需，W8 Decision：
   本批未搬 CLI（见 look_upon-diff.md #15），需决定保留薄 CLI 或迁到 `vools.db` 子命令。
4. 真实 PG / JDBC 链路待验（无凭据），shim 不伪造连接成功。

T0.5.2 已交付的库侧 API：`vools/db/look_upon.py`（LookUponX + PgBackend + JdbcBackend），
上述 shim 可直接 re-export。
